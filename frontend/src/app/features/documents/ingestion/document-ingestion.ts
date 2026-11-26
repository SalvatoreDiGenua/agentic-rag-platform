import { HttpEventType } from '@angular/common/http';
import { Signal, computed, effect, inject, signal } from '@angular/core';
import { TranslocoService } from '@jsverse/transloco';
import { createRequestLockContext, RequestLockService } from 'ngx-request-lock';
import {
  catchError,
  EMPTY,
  exhaustMap,
  filter,
  firstValueFrom,
  merge,
  Subject,
  tap,
  timer,
} from 'rxjs';
import { IngestionJob, IngestionService } from '../../../api';
import {
  getApiErrorMessage,
  getApiErrorStatus,
} from '../../../core/services/api-error/api-error-message';
import { PageVisibility } from '../../../core/services/page-visibility';
import { SnackbarService } from '../../../shared/services/snackbar';
import { DocumentUploadService } from './document-upload';

const MAX_BULK_FILES = 10;
const MAX_BULK_FILE_BYTES = 50 * 1024 * 1024;
const MAX_FILE_BYTES = 20 * 1024 * 1024;
const DOCUMENT_UPLOAD_LOCK_ID = 'documents-bulk-upload';

export class DocumentIngestion {
  private readonly visibility = inject(PageVisibility);
  private readonly api = inject(IngestionService);
  private readonly documentUpload = inject(DocumentUploadService);
  private readonly snackbar = inject(SnackbarService);
  private readonly t = inject(TranslocoService);
  private readonly requestLocks = inject(RequestLockService);
  readonly uploadPhase = signal<'idle' | 'uploading' | 'accepting'>('idle');
  readonly isUploading = this.requestLocks.isPending(DOCUMENT_UPLOAD_LOCK_ID);
  readonly uploadProgress = signal<number | null>(null);
  readonly jobs = signal<IngestionJob[]>([]);
  readonly jobsError = signal('');
  readonly jobsNeedAttention = computed(
    () =>
      !!this.jobsError() ||
      this.jobs().some((job) =>
        ['pending', 'processing', 'failed'].includes(job.status),
      ),
  );
  readonly jobActionErrors = signal<Record<string, string>>({});
  readonly submissionError = signal('');
  private readonly uncertainSubmission = signal<{
    files: File[];
    scope: string | undefined;
  } | null>(null);
  readonly canRetrySubmission = computed(() => {
    const submission = this.uncertainSubmission();
    return submission !== null && submission.scope === this.collectionId();
  });
  private readonly jobsRefresh = new Subject<void>();
  private jobsEpoch = 0;
  readonly uploadFailures = signal<{ filename: string; error: string }[]>([]);

  constructor(
    private readonly collectionId: Signal<string | undefined>,
    active: Signal<boolean>,
    private readonly onDocumentsReady: () => void,
  ) {
    effect(() => {
      this.collectionId();
      this.jobs.set([]);
      this.jobsError.set('');
      this.jobActionErrors.set({});
    });
    effect((onCleanup) => {
      const scope = this.collectionId();
      if (!active() || !this.visibility.visible()) return;
      const subscription = merge(timer(0, 5000), this.jobsRefresh)
        .pipe(
          exhaustMap(() => {
            const epoch = this.jobsEpoch;
            return this.api.listIngestionJobs(scope).pipe(
              tap((jobs) => {
                if (epoch !== this.jobsEpoch) return;
                this.jobsError.set('');
                this.acceptJobs(jobs, scope, true);
              }),
              catchError((error) => {
                if (epoch === this.jobsEpoch)
                  this.jobsError.set(getApiErrorMessage(error));
                return EMPTY;
              }),
            );
          }),
        )
        .subscribe();
      onCleanup(() => subscription.unsubscribe());
    });
  }

  refreshJobs(): void {
    this.jobsRefresh.next();
  }

  jobProgress(job: IngestionJob): number | null {
    if (!['extracting', 'chunking', 'embedding'].includes(job.stage))
      return null;
    return job.total_units && job.total_units > 0
      ? Math.min(100, Math.floor((job.completed_units / job.total_units) * 100))
      : null;
  }

  jobPending(id: string): boolean {
    return this.requestLocks.isPending(this.jobLockId(id))();
  }

  private jobLockId(id: string): string {
    return `ingestion-job:${id}`;
  }

  private acceptJobs(
    jobs: IngestionJob[],
    scope: string | undefined,
    replace = false,
  ): void {
    if (scope !== this.collectionId()) return;
    const scoped = jobs.filter(
      (job) => (job.collection_id ?? undefined) === scope,
    );
    const previous = this.jobs();
    const readyIds = new Set(
      previous.filter((job) => job.status === 'ready').map((job) => job.id),
    );
    const newlyReady = scoped.some(
      (job) => job.status === 'ready' && !readyIds.has(job.id),
    );
    if (replace) {
      this.jobs.set(scoped);
    } else {
      const incomingIds = new Set(scoped.map((job) => job.id));
      this.jobs.set([
        ...scoped,
        ...previous.filter((job) => !incomingIds.has(job.id)),
      ]);
    }
    if (newlyReady) this.onDocumentsReady();
  }

  async recoverJob(
    job: IngestionJob,
    action: 'retry' | 'cancel',
  ): Promise<void> {
    if (
      this.jobPending(job.id) ||
      (action === 'retry' ? !job.retryable : !job.cancellable)
    )
      return;
    const scope = this.collectionId();
    this.jobsEpoch++;
    this.jobActionErrors.update((errors) => ({ ...errors, [job.id]: '' }));
    try {
      const options = {
        context: createRequestLockContext(this.jobLockId(job.id)),
      };
      const result = await firstValueFrom(
        action === 'retry'
          ? this.api.retryIngestionJob(job.id, scope, 'body', false, options)
          : this.api.cancelIngestionJob(job.id, scope, 'body', false, options),
      );
      this.jobsEpoch++;
      this.acceptJobs([result], scope);
      if (action === 'cancel' && result.status === 'ready')
        this.snackbar.success(this.t.translate('documents.jobs.alreadyReady'));
    } catch (error) {
      if (scope === this.collectionId())
        this.jobActionErrors.update((errors) => ({
          ...errors,
          [job.id]:
            getApiErrorStatus(error) === 409
              ? this.t.translate('documents.jobs.conflict')
              : getApiErrorMessage(error),
        }));
    } finally {
      if (scope === this.collectionId()) this.refreshJobs();
    }
  }

  retrySubmission(): void {
    const selection = this.uncertainSubmission();
    if (selection && selection.scope === this.collectionId())
      void this.uploadFiles(selection.files);
  }

  async uploadFiles(files: File[]): Promise<void> {
    if (!files.length || this.isUploading()) return;
    const pdfFiles = files.filter((file) =>
      file.name.toLowerCase().endsWith('.pdf'),
    );
    if (pdfFiles.length !== files.length) {
      this.snackbar.warning(this.t.translate('documents.pdfOnly'));
      if (!pdfFiles.length) return;
    }
    if (pdfFiles.length > MAX_BULK_FILES) {
      this.snackbar.warning(this.t.translate('documents.fileLimit'));
      return;
    }
    if (pdfFiles.some((file) => file.size > MAX_FILE_BYTES)) {
      this.snackbar.warning(this.t.translate('documents.perFileLimit'));
      return;
    }
    if (
      pdfFiles.reduce((bytes, file) => bytes + file.size, 0) >
      MAX_BULK_FILE_BYTES
    ) {
      this.snackbar.warning(this.t.translate('documents.sizeLimit'));
      return;
    }

    this.uploadFailures.set([]);
    this.uploadProgress.set(null);
    this.submissionError.set('');
    this.uploadPhase.set('uploading');
    const scope = this.collectionId();
    try {
      const response = await firstValueFrom(
        this.documentUpload
          .upload(
            pdfFiles,
            createRequestLockContext(DOCUMENT_UPLOAD_LOCK_ID),
            scope,
          )
          .pipe(
            tap((event) => {
              if (event.type === HttpEventType.UploadProgress) {
                const progress = event.total
                  ? Math.min(
                      100,
                      Math.floor((event.loaded / event.total) * 100),
                    )
                  : null;
                this.uploadProgress.set(progress);
                if (progress === 100) this.uploadPhase.set('accepting');
              }
            }),
            filter((event) => event.type === HttpEventType.Response),
          ),
      );
      if (!response.body || response.body.items.length !== pdfFiles.length) {
        throw new Error(this.t.translate('documents.incompleteResponse'));
      }
      this.jobsEpoch++;
      this.acceptJobs(
        response.body.items.flatMap((item) => (item.job ? [item.job] : [])),
        scope,
      );
      if (scope === this.collectionId()) {
        this.uploadFailures.set(
          response.body.items.flatMap((item) =>
            item.error ? [{ filename: item.filename, error: item.error }] : [],
          ),
        );
        this.uncertainSubmission.set(null);
        this.snackbar.success(this.t.translate('documents.jobs.accepted'));
      }
    } catch (error) {
      if (scope === this.collectionId()) {
        this.uncertainSubmission.set({ files: pdfFiles, scope });
        this.submissionError.set(getApiErrorMessage(error));
      }
    } finally {
      this.uploadPhase.set('idle');
      if (scope === this.collectionId()) this.refreshJobs();
    }
  }
}

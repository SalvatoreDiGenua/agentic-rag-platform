import { HttpEventType } from '@angular/common/http';
import {
  Component,
  computed,
  effect,
  inject,
  input,
  output,
  signal,
} from '@angular/core';
import { rxResource } from '@angular/core/rxjs-interop';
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
import { MatButtonModule } from '@angular/material/button';
import { MatIconModule } from '@angular/material/icon';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { MatProgressSpinnerModule } from '@angular/material/progress-spinner';
import { MatPaginatorModule, PageEvent } from '@angular/material/paginator';
import { MatTableModule } from '@angular/material/table';
import {
  IngestionJob,
  IngestionService,
  DocumentsService,
  CollectionsService,
  DocumentSummary,
} from '../../api';
import {
  getApiErrorMessage,
  getApiErrorStatus,
} from '../../core/services/api-error/api-error-message';
import { DocumentUploadService } from '../../core/services/documents/document-upload';
import { PageVisibility } from '../../core/services/page-visibility';
import { SnackbarService } from '../../shared/services/snackbar';
import { DatePipe } from '@angular/common';
import { DocumentGraphStatus } from './document-graph-status';
import { TranslocoPipe, TranslocoService } from '@jsverse/transloco';

const MAX_BULK_FILES = 10;
const MAX_BULK_FILE_BYTES = 50 * 1024 * 1024;
const MAX_FILE_BYTES = 20 * 1024 * 1024;
const DOCUMENT_UPLOAD_LOCK_ID = 'documents-bulk-upload';

@Component({
  selector: 'app-documents',
  templateUrl: './documents.html',
  styleUrl: './documents.scss',
  imports: [
    MatTableModule,
    MatButtonModule,
    MatIconModule,
    MatProgressBarModule,
    MatProgressSpinnerModule,
    MatPaginatorModule,
    DatePipe,
    DocumentGraphStatus,
    TranslocoPipe,
  ],
})
export class Documents {
  readonly active = input(true);
  private readonly visibility = inject(PageVisibility);
  readonly collectionId = input<string>();
  readonly graphRefreshKey = input<string>();
  readonly documentsChanged = output<void>();
  private readonly collectionsService = inject(CollectionsService);
  private readonly documentsService = inject(DocumentsService);
  private readonly ingestion = inject(IngestionService);
  private readonly documentUpload = inject(DocumentUploadService);
  private readonly snackbar = inject(SnackbarService);
  private readonly t = inject(TranslocoService);
  private readonly requestLocks = inject(RequestLockService);
  readonly uploadPhase = signal<'idle' | 'uploading' | 'accepting'>('idle');
  readonly isUploading = this.requestLocks.isPending(DOCUMENT_UPLOAD_LOCK_ID);
  readonly uploadProgress = signal<number | null>(null);
  readonly uploadTotal = signal(0);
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
  readonly uncertainSubmission = signal<{
    files: File[];
    scope: string | undefined;
  } | null>(null);
  readonly canRetrySubmission = computed(
    () =>
      this.uncertainSubmission()?.scope === this.collectionId() &&
      !!this.uncertainSubmission(),
  );
  private readonly jobsRefresh = new Subject<void>();
  private jobsEpoch = 0;
  readonly uploadFailures = signal<{ filename: string; error: string }[]>([]);
  readonly pageSize = signal(5);
  readonly pageIndex = signal(0);

  readonly documentsResource = rxResource({
    params: () => ({ collectionId: this.collectionId() }),
    stream: ({ params }) =>
      params.collectionId
        ? this.collectionsService.listDocumentsCollectionsCollectionIdDocumentsGet(
            params.collectionId,
          )
        : this.documentsService.listDocumentsDocumentsGet(),
  });

  readonly isLoading = this.documentsResource.isLoading;
  readonly filteredDocuments = computed(
    () => this.documentsResource.value() ?? [],
  );
  readonly dataSource = computed(() =>
    this.filteredDocuments().slice(
      this.pageIndex() * this.pageSize(),
      (this.pageIndex() + 1) * this.pageSize(),
    ),
  );
  readonly paginationLength = computed(() => this.filteredDocuments().length);
  readonly displayedColumns = [
    'filename',
    'page_count',
    'status',
    'upload_date',
    'actions',
  ];

  constructor() {
    effect(() => {
      this.collectionId();
      this.jobs.set([]);
      this.jobsError.set('');
      this.jobActionErrors.set({});
    });
    effect((onCleanup) => {
      const scope = this.collectionId();
      if (!this.active() || !this.visibility.visible()) return;
      const subscription = merge(timer(0, 5000), this.jobsRefresh)
        .pipe(
          exhaustMap(() => {
            const epoch = this.jobsEpoch;
            return this.ingestion.listIngestionJobs(scope).pipe(
              tap((jobs) => {
                if (epoch !== this.jobsEpoch) return;
                this.jobsError.set('');
                this.acceptJobs(jobs, scope, true);
              }),
              catchError((error) => {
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
    return this.requestLocks.isPending(`ingestion-job:${id}`)();
  }

  private acceptJobs(
    jobs: IngestionJob[],
    scope: string | undefined,
    replace = false,
  ): void {
    if (scope !== this.collectionId()) return;
    const previous = this.jobs();
    const scoped = jobs.filter(
      (job) => (job.collection_id ?? undefined) === scope,
    );
    const newlyReady = scoped.some(
      (job) =>
        job.status === 'ready' &&
        !previous.some((old) => old.id === job.id && old.status === 'ready'),
    );
    this.jobs.set(
      replace
        ? scoped
        : [
            ...scoped,
            ...previous.filter(
              (old) => !scoped.some((job) => job.id === old.id),
            ),
          ],
    );
    if (newlyReady) {
      this.documentsResource.reload();
      this.documentsChanged.emit();
    }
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
        context: createRequestLockContext(`ingestion-job:${job.id}`),
      };
      const result = await firstValueFrom(
        action === 'retry'
          ? this.ingestion.retryIngestionJob(
              job.id,
              scope,
              'body',
              false,
              options,
            )
          : this.ingestion.cancelIngestionJob(
              job.id,
              scope,
              'body',
              false,
              options,
            ),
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
    this.uploadTotal.set(pdfFiles.length);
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

  isDeletingDocument(documentId: string): boolean {
    return this.requestLocks.isPending(this.documentDeleteLockId(documentId))();
  }

  private documentDeleteLockId(documentId: string): string {
    return `delete-document:${documentId}`;
  }

  async removeDocument(document: DocumentSummary): Promise<void> {
    if (this.isDeletingDocument(document.id)) return;
    if (
      !confirm(
        this.t.translate('documents.confirmDelete', { name: document.name }),
      )
    )
      return;
    try {
      await firstValueFrom(
        this.documentsService.deleteDocumentDocumentsDocumentIdDelete(
          document.id,
          this.collectionId(),
          'body',
          false,
          {
            context: createRequestLockContext(
              this.documentDeleteLockId(document.id),
            ),
          },
        ),
      );
      this.snackbar.success(this.t.translate('documents.deleted'));
      this.documentsResource.reload();
      this.documentsChanged.emit();
    } catch {
      this.snackbar.error(this.t.translate('documents.deleteError'));
    }
  }

  onPageChange(event: PageEvent): void {
    this.pageSize.set(event.pageSize);
    this.pageIndex.set(event.pageIndex);
  }

  onFileSelected(event: Event): void {
    const input = event.target as HTMLInputElement;
    if (input.files?.length) void this.uploadFiles(Array.from(input.files));
    input.value = '';
  }
}

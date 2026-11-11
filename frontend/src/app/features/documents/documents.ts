import { HttpEventType } from '@angular/common/http';
import {
  Component,
  computed,
  inject,
  input,
  output,
  signal,
} from '@angular/core';
import { rxResource } from '@angular/core/rxjs-interop';
import { createRequestLockContext, RequestLockService } from 'ngx-request-lock';
import { filter, firstValueFrom, tap } from 'rxjs';
import { MatButtonModule } from '@angular/material/button';
import { MatIconModule } from '@angular/material/icon';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { MatProgressSpinnerModule } from '@angular/material/progress-spinner';
import { MatPaginatorModule, PageEvent } from '@angular/material/paginator';
import { MatTableModule } from '@angular/material/table';
import {
  DocumentBulkUploadResult,
  DocumentsService,
  CollectionsService,
  DocumentSummary,
} from '../../api';
import { ApiHttpError } from '../../core/services/api-error/api-http-error';
import { DocumentUploadService } from '../../core/services/documents/document-upload';
import { SnackbarService } from '../../shared/services/snackbar';
import { DatePipe } from '@angular/common';
import { DocumentGraphStatus } from './document-graph-status';
import { TranslocoPipe, TranslocoService } from '@jsverse/transloco';

const MAX_BULK_FILES = 10;
const MAX_BULK_FILE_BYTES = 50 * 1024 * 1024;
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
  readonly collectionId = input<string>();
  readonly documentsChanged = output<void>();
  private readonly collectionsService = inject(CollectionsService);
  private readonly documentsService = inject(DocumentsService);
  private readonly documentUpload = inject(DocumentUploadService);
  private readonly snackbar = inject(SnackbarService);
  private readonly t = inject(TranslocoService);
  private readonly requestLocks = inject(RequestLockService);
  readonly uploadPhase = signal<'idle' | 'uploading' | 'processing'>('idle');
  readonly isUploading = this.requestLocks.isPending(DOCUMENT_UPLOAD_LOCK_ID);
  readonly uploadProgress = signal<number | null>(null);
  readonly uploadTotal = signal(0);
  readonly processedFiles = signal(0);
  readonly processingProgress = computed(() =>
    this.uploadTotal()
      ? Math.floor((this.processedFiles() / this.uploadTotal()) * 100)
      : 0,
  );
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
    this.processedFiles.set(0);
    this.uploadPhase.set('uploading');
    let results: DocumentBulkUploadResult[] = [];
    try {
      const response = await firstValueFrom(
        this.documentUpload
          .upload(
            pdfFiles,
            createRequestLockContext(DOCUMENT_UPLOAD_LOCK_ID),
            this.collectionId(),
          )
          .pipe(
            tap((event) => {
              if (event.type === HttpEventType.UploadProgress && event.total) {
                const progress = Math.min(
                  100,
                  Math.floor((event.loaded / event.total) * 100),
                );
                this.uploadProgress.set(progress);
                if (progress === 100) this.uploadPhase.set('processing');
              } else if (
                event.type === HttpEventType.DownloadProgress &&
                event.partialText
              ) {
                this.uploadPhase.set('processing');
                results = completedUploadResults(event.partialText);
                this.processedFiles.set(results.length);
              }
            }),
            filter((event) => event.type === HttpEventType.Response),
          ),
      );
      results = completedUploadResults(response.body ?? '');
      if (results.length !== pdfFiles.length) {
        throw new Error(this.t.translate('documents.incompleteResponse'));
      }
      const uploaded = results.filter(({ document }) => document).length;
      const failed = results.length - uploaded;
      if (failed) {
        this.snackbar.warning(
          this.t.translate('documents.partialUpload', { uploaded, failed }),
        );
      } else {
        this.snackbar.success(
          this.t.translate('documents.uploadSuccess', { uploaded }),
        );
      }
    } catch (error) {
      if (!(error instanceof ApiHttpError)) {
        this.snackbar.error(this.t.translate('documents.uploadInterrupted'));
      }
    } finally {
      this.uploadFailures.set(
        results.flatMap(({ filename, error }) =>
          error ? [{ filename, error }] : [],
        ),
      );
      this.uploadPhase.set('idle');
      this.pageIndex.set(0);
      this.documentsResource.reload();
      this.documentsChanged.emit();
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

function completedUploadResults(text: string): DocumentBulkUploadResult[] {
  const complete = text.slice(0, text.lastIndexOf('\n') + 1);
  return complete
    .split('\n')
    .filter(Boolean)
    .map((line) => JSON.parse(line));
}

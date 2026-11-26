import { DatePipe } from '@angular/common';
import {
  Component,
  computed,
  inject,
  input,
  output,
  signal,
} from '@angular/core';
import { rxResource } from '@angular/core/rxjs-interop';
import { MatButtonModule } from '@angular/material/button';
import { MatIconModule } from '@angular/material/icon';
import { MatPaginatorModule, PageEvent } from '@angular/material/paginator';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { MatProgressSpinnerModule } from '@angular/material/progress-spinner';
import { MatTableModule } from '@angular/material/table';
import { TranslocoPipe, TranslocoService } from '@jsverse/transloco';
import { createRequestLockContext, RequestLockService } from 'ngx-request-lock';
import { firstValueFrom } from 'rxjs';
import {
  CollectionsService,
  DocumentSummary,
  DocumentsService,
} from '../../api';
import { SnackbarService } from '../../shared/services/snackbar';
import { DocumentGraphStatus } from './document-graph-status';
import { DocumentIngestion } from './ingestion/document-ingestion';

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
  readonly collectionId = input<string>();
  readonly graphRefreshKey = input<string>();
  readonly documentsChanged = output<void>();
  private readonly collectionsService = inject(CollectionsService);
  private readonly documentsService = inject(DocumentsService);
  private readonly snackbar = inject(SnackbarService);
  private readonly t = inject(TranslocoService);
  private readonly requestLocks = inject(RequestLockService);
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

  readonly ingestion = new DocumentIngestion(
    this.collectionId,
    this.active,
    () => this.refreshDocuments(),
  );

  private refreshDocuments(): void {
    this.documentsResource.reload();
    this.documentsChanged.emit();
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
      this.refreshDocuments();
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
    if (input.files?.length)
      void this.ingestion.uploadFiles(Array.from(input.files));
    input.value = '';
  }
}

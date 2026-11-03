import { Component, computed, inject, signal } from '@angular/core';
import { rxResource } from '@angular/core/rxjs-interop';
import { HttpClient } from '@angular/common/http';
import { firstValueFrom } from 'rxjs';
import { MatButtonModule } from '@angular/material/button';
import { MatIconModule } from '@angular/material/icon';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { MatProgressSpinnerModule } from '@angular/material/progress-spinner';
import { MatPaginatorModule, PageEvent } from '@angular/material/paginator';
import { MatTableModule } from '@angular/material/table';
import { DocumentsService, Configuration } from '../../api';
import { SnackbarService } from '../../shared/services/snackbar';
import { DatePipe } from '@angular/common';

interface DocumentSummary {
  id: string;
  name: string;
  uploaded_at: string | null;
  page_count: number;
}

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
  ],
})
export class Documents {
  private readonly http = inject(HttpClient);
  private readonly api = inject(Configuration);
  private readonly documentsService = inject(DocumentsService);
  private readonly snackbar = inject(SnackbarService);
  readonly isUploading = signal(false);
  readonly uploadProgress = signal(0);
  readonly pageSize = signal(5);
  readonly pageIndex = signal(0);

  readonly documentsResource = rxResource({
    stream: () =>
      this.http.get<DocumentSummary[]>(`${this.api.basePath}/documents`, {
        withCredentials: true,
      }),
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

  async uploadFiles(files: FileList): Promise<void> {
    if (!files.length || this.isUploading()) return;
    const pdfFiles = Array.from(files).filter(
      (file) =>
        file.type === 'application/pdf' ||
        file.name.toLowerCase().endsWith('.pdf'),
    );
    if (pdfFiles.length !== files.length) {
      this.snackbar.warning('Sono ammessi solamente file PDF.');
      if (!pdfFiles.length) return;
    }
    this.isUploading.set(true);
    this.uploadProgress.set(0);
    let uploaded = 0;
    try {
      for (const file of pdfFiles) {
        await firstValueFrom(
          this.documentsService.uploadDocumentDocumentsPost(file),
        );
        uploaded++;
        this.uploadProgress.set(Math.round((uploaded / pdfFiles.length) * 100));
      }
      this.snackbar.success(
        uploaded === 1
          ? 'Documento caricato correttamente.'
          : `${uploaded} documenti caricati.`,
        'Upload completato',
      );
    } catch {
      this.snackbar.error(`Upload interrotto dopo ${uploaded} file caricati.`);
    } finally {
      this.isUploading.set(false);
      this.pageIndex.set(0);
      this.documentsResource.reload();
    }
  }

  async removeDocument(document: DocumentSummary): Promise<void> {
    if (!confirm(`Eliminare definitivamente "${document.name}"?`)) return;
    try {
      await firstValueFrom(
        this.documentsService.deleteDocumentDocumentsDocumentIdDelete(
          document.id,
        ),
      );
      this.snackbar.success('Documento eliminato.');
      this.documentsResource.reload();
    } catch {
      this.snackbar.error('Impossibile eliminare il documento.');
    }
  }

  onPageChange(event: PageEvent): void {
    this.pageSize.set(event.pageSize);
    this.pageIndex.set(event.pageIndex);
  }

  onFileSelected(event: Event): void {
    const input = event.target as HTMLInputElement;
    if (input.files?.length) void this.uploadFiles(input.files);
    input.value = '';
  }
}

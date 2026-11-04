import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import {
  Component,
  computed,
  DestroyRef,
  effect,
  inject,
  Signal,
  signal,
} from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MAT_DIALOG_DATA, MatDialogRef } from '@angular/material/dialog';
import { MatIconModule } from '@angular/material/icon';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatSelectModule } from '@angular/material/select';
import { MatProgressSpinnerModule } from '@angular/material/progress-spinner';
import { createRequestLockContext, RequestLockService } from 'ngx-request-lock';

import { ChatCitation } from '../../../../core/models/chat';
import {
  PdfViewer,
  PdfViewerHighlight,
} from '../../../../shared/components/pdf-viewer/pdf-viewer';
import { CitationSearchResult } from '../../../../shared/components/pdf-viewer/citation-search';
import { GetFileExtension } from '../../../../shared/pipes/get-file-extension';
import { DocumentFileService } from '../../../../core/services/documents/document-file';

@Component({
  selector: 'app-chat-citations-detail',
  templateUrl: './chat-citations-detail.html',
  styleUrl: './chat-citations-detail.scss',
  imports: [
    GetFileExtension,
    MatButtonModule,
    MatIconModule,
    MatFormFieldModule,
    MatProgressSpinnerModule,
    MatSelectModule,
    PdfViewer,
  ],
})
export class ChatCitationsDetail {
  private readonly destroyRef = inject(DestroyRef);
  private readonly documentFiles = inject(DocumentFileService);
  private readonly dialogRef = inject(MatDialogRef<ChatCitationsDetail>);
  private readonly citations = inject<ChatCitation[]>(MAT_DIALOG_DATA);
  private readonly requestLocks = inject(RequestLockService);
  private readonly pendingFileRequest = signal<Signal<boolean> | null>(null);

  readonly files = computed(() => {
    const files = new Map<string, ChatCitation[]>();

    for (const citation of this.citations) {
      const key = citation.document_id;
      files.set(key, [...(files.get(key) ?? []), citation]);
    }

    return [...files.entries()].map(([documentId, citations]) => ({
      documentId,
      filename: citations[0].filename,
      citations,
    }));
  });

  readonly selectedFileId = signal(this.citations[0]?.document_id ?? null);
  readonly selectedCitationPageIndex = signal(0);
  readonly selectedCitationIndex = signal(0);
  readonly citationMatch = signal<CitationSearchResult | null>(null);
  readonly pdfBlob = signal<Blob | null>(null);
  readonly loadingFile = computed(() => this.pendingFileRequest()?.() ?? false);
  readonly fileError = signal(false);

  readonly selectedFile = computed(
    () =>
      this.files().find((file) => file.documentId === this.selectedFileId()) ??
      null,
  );

  readonly citationPages = computed(() => {
    const pages = new Map<number, ChatCitation[]>();
    for (const citation of this.selectedFile()?.citations ?? []) {
      pages.set(citation.page_number, [
        ...(pages.get(citation.page_number) ?? []),
        citation,
      ]);
    }
    return [...pages.entries()].map(([pageNumber, citations]) => ({
      pageNumber,
      citations,
    }));
  });

  readonly selectedCitationPage = computed(
    () => this.citationPages()[this.selectedCitationPageIndex()] ?? null,
  );

  readonly selectedCitation = computed(
    () =>
      this.selectedCitationPage()?.citations[this.selectedCitationIndex()] ??
      null,
  );

  readonly isSelectedFilePdf = computed(
    () => this.selectedFile()?.filename.toLowerCase().endsWith('.pdf') ?? false,
  );

  readonly citationSearchTexts = computed(() => {
    const citation = this.selectedCitation();
    return citation &&
      citation.bounding_regions.length === 0 &&
      citation.text_quote.trim()
      ? [citation.text_quote]
      : [];
  });

  readonly matchPercent = computed(() => {
    const status = this.citationMatch();
    return status?.totalWords
      ? Math.round((status.matchedWords / status.totalWords) * 100)
      : null;
  });

  readonly citationHighlights = computed<PdfViewerHighlight[]>(() => {
    const citation = this.selectedCitation();
    if (!citation) return [];

    return citation.bounding_regions.flatMap((region) =>
      region.rects_in.flatMap((rect) => {
        if (
          rect.length !== 4 ||
          rect.some((value) => !Number.isFinite(value))
        ) {
          return [];
        }
        const [x, y, width, height] = rect;
        return [
          {
            page: region.page_number,
            x,
            y,
            width,
            height,
            unit: 'inches' as const,
            color: [255, 220, 0] as [number, number, number],
            opacity: 0.45,
            thickness: 10,
          },
        ];
      }),
    );
  });

  private readonly cachedFiles = new Map<string, Blob>();
  private loadGeneration = 0;

  constructor() {
    effect(() => {
      const file = this.selectedFile();
      if (!file) {
        this.loadGeneration++;
        this.pendingFileRequest.set(null);
        this.pdfBlob.set(null);
        return;
      }
      this.loadFile(file.documentId);
    });
  }

  close(): void {
    this.dialogRef.close();
  }

  selectFile(documentId: string): void {
    if (documentId === this.selectedFileId()) return;
    this.selectedCitationPageIndex.set(0);
    this.selectedCitationIndex.set(0);
    this.citationMatch.set(null);
    this.selectedFileId.set(documentId);
  }

  selectCitation(index: number): void {
    if (index === this.selectedCitationPageIndex()) return;
    this.selectedCitationPageIndex.set(index);
    this.selectedCitationIndex.set(0);
    this.citationMatch.set(null);
  }

  selectExcerpt(index: number): void {
    if (index === this.selectedCitationIndex()) return;
    this.selectedCitationIndex.set(index);
    this.citationMatch.set(null);
  }

  onCitationMatch(match: CitationSearchResult): void {
    this.citationMatch.set(match);
  }

  retryFile(): void {
    const id = this.selectedFileId();
    if (id) this.loadFile(id);
  }

  private loadFile(documentId: string): void {
    const generation = ++this.loadGeneration;
    const cached = this.cachedFiles.get(documentId);
    this.fileError.set(false);
    if (cached) {
      this.pdfBlob.set(cached);
      this.pendingFileRequest.set(null);
      return;
    }

    this.pdfBlob.set(null);
    const lockId = `citation-pdf:${this.dialogRef.id}:${generation}`;
    this.pendingFileRequest.set(this.requestLocks.isPending(lockId));
    this.documentFiles
      .getPdf(documentId, createRequestLockContext(lockId))
      .pipe(takeUntilDestroyed(this.destroyRef))
      .subscribe({
        next: (blob) => {
          this.cachedFiles.set(documentId, blob);
          if (generation !== this.loadGeneration) return;
          this.pdfBlob.set(blob);
        },
        error: () => {
          if (generation !== this.loadGeneration) return;
          this.pdfBlob.set(null);
          this.fileError.set(true);
        },
      });
  }
}

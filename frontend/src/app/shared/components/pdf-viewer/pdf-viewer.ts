import { Component, effect, inject, input, signal } from '@angular/core';
import { buildCitationSearchTerms } from './citation-search';
import {
  NgxExtendedPdfViewerModule,
  NgxExtendedPdfViewerService,
  PdfSrcType,
} from 'ngx-extended-pdf-viewer';

export interface PdfViewerHighlight {
  page: number;
  x: number;
  y: number;
  width: number;
  height: number;
  color?: [number, number, number];
  opacity?: number;
  thickness?: number;
  unit?: 'normalized' | 'inches';
}

@Component({
  selector: 'app-pdf-viewer',
  templateUrl: './pdf-viewer.html',
  styleUrl: './pdf-viewer.scss',
  imports: [NgxExtendedPdfViewerModule],
})
export class PdfViewer {
  readonly src = input.required<PdfSrcType>();
  readonly page = input(1);
  readonly height = input('100%');
  readonly showToolbar = input(true);
  readonly textLayer = input(true);
  readonly handTool = input(false);
  readonly showSidebarButton = input(false);
  readonly showOpenFileButton = input(false);
  readonly showPrintButton = input(true);
  readonly showDownloadButton = input(false);
  readonly highlightText = input<string | null>(null);
  readonly highlightTexts = input<string[]>([]);
  readonly highlights = input<PdfViewerHighlight[]>([]);

  private readonly pdfLoaded = signal(false);
  private readonly appliedHighlightPages = signal(new Set<number>());
  private searchGeneration = 0;
  private lastSearchKey = '';

  private readonly pdfViewerService = inject(NgxExtendedPdfViewerService);

  constructor() {
    effect(() => {
      const loaded = this.pdfLoaded();
      const page = this.page();
      const texts = this.highlightTexts();
      const legacyText = this.highlightText();
      if (!loaded) return;

      const quotes = texts.length ? texts : legacyText ? [legacyText] : [];
      void this.highlightCitationText(page, quotes);
    });
  }

  onPdfLoaded(): void {
    this.pdfLoaded.set(true);
    this.appliedHighlightPages.set(new Set());
  }

  onPdfLoadingStarts(): void {
    this.searchGeneration++;
    this.lastSearchKey = '';
    this.pdfLoaded.set(false);
    this.appliedHighlightPages.set(new Set());
  }

  // The PDF.js text layer may finish after the PDF loading event. Retrying
  // after that page renders avoids losing the highlight on the first opening.
  onTextLayerRendered(event: { pageNumber: number }): void {
    if (!this.pdfLoaded() || event.pageNumber !== this.page()) return;
    const texts = this.highlightTexts();
    const legacyText = this.highlightText();
    const quotes = texts.length ? texts : legacyText ? [legacyText] : [];
    void this.highlightCitationText(this.page(), quotes);
  }

  private async highlightCitationText(page: number, quotes: string[]): Promise<void> {
    const generation = ++this.searchGeneration;
    if (!quotes.some((quote) => quote.trim())) return;

    let pageText: string;
    try {
      // PDF.js and pypdf normalize text differently: use the text extracted
      // by the viewer itself to identify the visible citation passage.
      pageText = await this.pdfViewerService.getPageAsText(page);
    } catch {
      // The text layer may not be ready yet. onTextLayerRendered retries.
      return;
    }

    if (generation !== this.searchGeneration || !this.pdfLoaded() || this.page() !== page) {
      return;
    }

    const terms = buildCitationSearchTerms(quotes, pageText);
    if (!terms.length) return;

    const key = JSON.stringify([page, terms]);
    if (key === this.lastSearchKey) return;

    // Restrict to the cited page: the same phrase might appear elsewhere.
    // The backend currently has no PDF coordinates (bounding_regions=[]),
    // so text search is the accurate, non-destructive fallback.
    const applied = this.pdfViewerService.find(
      terms.length === 1 ? terms[0] : terms,
      {
        highlightAll: true,
        findMultiple: terms.length > 1,
        matchCase: false,
        matchDiacritics: false,
        // The dialog already navigates to the cited page. Searching a
        // repeated phrase must not jump to another page in the document.
        dontScrollIntoView: true,
      },
    );

    if (applied) this.lastSearchKey = key;
  }

  async onAnnotationEditorLayerRendered(event: {
    pageNumber: number;
    source?: {
      pdfPage?: {
        view?: number[];
      };
    };
  }): Promise<void> {
    const pageNumber = event.pageNumber;

    if (this.appliedHighlightPages().has(pageNumber)) {
      return;
    }

    const pageHighlights = this.highlights().filter(
      (highlight) => highlight.page === pageNumber,
    );

    if (!pageHighlights.length) {
      return;
    }

    const pageView = event.source ?? this.getPageView(pageNumber);
    const pageSize = pageView?.pdfPage?.view;

    if (!pageSize || pageSize.length < 4) {
      return;
    }

    const pageWidthPoints = Math.abs(pageSize[2] - pageSize[0]);
    const pageHeightPoints = Math.abs(pageSize[3] - pageSize[1]);
    const pointsPerInch = 72;

    if (!pageWidthPoints || !pageHeightPoints) {
      return;
    }

    let applied = false;

    for (const highlight of pageHighlights) {
      if (highlight.unit !== 'inches') {
        continue;
      }

      const left = (highlight.x * pointsPerInch) / pageWidthPoints;
      const right =
        ((highlight.x + highlight.width) * pointsPerInch) / pageWidthPoints;
      const top = 1 - (highlight.y * pointsPerInch) / pageHeightPoints;
      const bottom =
        1 -
        ((highlight.y + highlight.height) * pointsPerInch) / pageHeightPoints;

      if (
        left < 0 ||
        right <= left ||
        bottom < 0 ||
        top <= bottom ||
        left > 1 ||
        bottom > 1
      ) {
        continue;
      }

      await this.pdfViewerService.addHighlightToAnnotationLayer(
        highlight.color ?? [255, 220, 0],
        pageNumber - 1,
        `${left * 100}%`,
        `${bottom * 100}%`,
        `${right * 100}%`,
        `${top * 100}%`,
        highlight.thickness ?? 10,
        0,
        highlight.opacity ?? 0.45,
      );

      applied = true;
    }

    if (!applied) {
      return;
    }

    const first = pageHighlights[0];

    if (pageNumber === this.page() && first.unit === 'inches') {
      const top = (first.y * pointsPerInch) / pageHeightPoints;

      this.pdfViewerService.scrollPageIntoView(pageNumber, {
        top: `${Math.max(0, Math.min(100, top * 100 - 8))}%`,
        left: `${Math.max(
          0,
          Math.min(
            100,
            ((first.x * pointsPerInch) / pageWidthPoints) * 100 - 8,
          ),
        )}%`,
      });
    }

    this.appliedHighlightPages.update((pages) => {
      const next = new Set(pages);
      next.add(pageNumber);
      return next;
    });
  }

  private getPageView(
    pageNumber: number,
  ): { pdfPage?: { view?: number[] } } | null {
    const pdfViewerApplication = (
      globalThis as {
        PDFViewerApplication?: {
          pdfViewer?: {
            getPageView: (
              index: number,
            ) => { pdfPage?: { view?: number[] } } | null;
          };
        };
      }
    ).PDFViewerApplication;

    return pdfViewerApplication?.pdfViewer?.getPageView(pageNumber - 1) ?? null;
  }
}

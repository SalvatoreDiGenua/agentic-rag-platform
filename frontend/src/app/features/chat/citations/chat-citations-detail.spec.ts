import { provideHttpClient, withInterceptors } from '@angular/common/http';
import {
  HttpTestingController,
  provideHttpClientTesting,
} from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { Component, input, output } from '@angular/core';
import { By } from '@angular/platform-browser';
import { MAT_DIALOG_DATA, MatDialogRef } from '@angular/material/dialog';
import { requestLockInterceptor } from 'ngx-request-lock';
import { vi } from 'vitest';
import { TranslocoTestingModule } from '@jsverse/transloco';

import { provideApi } from '../../../api';
import { ChatCitation } from '../../../core/models/chat';
import {
  ChatCitationsDetail,
  ChatCitationsDetailData,
} from './chat-citations-detail';
import {
  PdfViewer,
  PdfViewerHighlight,
} from '../../../shared/components/pdf-viewer/pdf-viewer';
import { CitationSearchResult } from '../../../shared/components/pdf-viewer/citation-search';
import { italianTestTranslations } from '../../../testing/transloco-test';

@Component({ selector: 'app-pdf-viewer', template: '' })
class PdfViewerStub {
  readonly src = input<Blob>();
  readonly page = input(1);
  readonly highlights = input<PdfViewerHighlight[]>([]);
  readonly highlightTexts = input<string[]>([]);
  readonly height = input('100%');
  readonly citationMatch = output<CitationSearchResult>();
}

const sources: ChatCitation[] = [
  {
    document_id: 'doc-one',
    filename: 'CREAZIONE DI IMPRESA e strategie di sviluppo.pdf',
    page_number: 11,
    text_quote:
      'Prima citazione: analisi dei risultati del progetto originale.',
    bounding_regions: [],
  },
  {
    document_id: 'doc-one',
    filename: 'CREAZIONE DI IMPRESA e strategie di sviluppo.pdf',
    page_number: 11,
    text_quote: 'Seconda citazione diversa sulla stessa pagina del documento.',
    bounding_regions: [],
  },
  {
    document_id: 'doc-one',
    filename: 'CREAZIONE DI IMPRESA e strategie di sviluppo.pdf',
    page_number: 24,
    text_quote:
      'La soluzione IBRIDA: progetto affidato ad una coppia di manager.',
    bounding_regions: [],
  },
  {
    document_id: 'doc-two',
    filename: 'Documento con un nome abbastanza lungo per la sidebar.pdf',
    page_number: 2,
    text_quote:
      'La seconda fonte di informazioni viene esaminata nel dettaglio.',
    bounding_regions: [],
  },
];

describe('ChatCitationsDetail', () => {
  const close = vi.fn();
  let component: ChatCitationsDetail;

  beforeEach(() => {
    vi.clearAllMocks();
    TestBed.configureTestingModule({
      imports: [
        TranslocoTestingModule.forRoot({
          langs: { it: italianTestTranslations },
          translocoConfig: { defaultLang: 'it', availableLangs: ['it'] },
          preloadLangs: true,
        }),
      ],
      providers: [
        { provide: MAT_DIALOG_DATA, useValue: { citations: sources } },
        { provide: MatDialogRef, useValue: { id: 'citation-dialog', close } },
        provideHttpClient(withInterceptors([requestLockInterceptor])),
        provideHttpClientTesting(),
        provideApi({ basePath: '/api' }),
      ],
    });
    component = TestBed.runInInjectionContext(() => new ChatCitationsDetail());
  });

  it('keeps exact backend quotes and groups sources by document and page', () => {
    expect(component.files()).toHaveLength(2);
    expect(component.files()[0].filename).toBe(sources[0].filename);
    expect(component.citationPages().map((page) => page.pageNumber)).toEqual([
      11, 24,
    ]);
    expect(component.selectedCitation()).toBe(sources[0]);
    expect(component.citationSearchTexts()).toEqual([sources[0].text_quote]);

    component.selectExcerpt(1);
    expect(component.selectedCitation()).toBe(sources[1]);
    expect(component.citationSearchTexts()).toEqual([sources[1].text_quote]);

    component.selectCitation(1);
    expect(component.selectedCitation()).toBe(sources[2]);
    expect(component.citationSearchTexts()).toEqual([sources[2].text_quote]);
  });

  it('shows matching information without falsely claiming the whole text matched', () => {
    component.onCitationMatch({
      matchedWords: 12,
      totalWords: 20,
      terms: ['estratto presente'],
    });
    expect(component.matchPercent()).toBe(60);
    component.selectCitation(1);
    expect(component.citationMatch()).toBeNull();
    expect(component.matchPercent()).toBeNull();

    component.onCitationMatch({ matchedWords: 0, totalWords: 20, terms: [] });
    expect(component.matchPercent()).toBe(0);
  });

  it('resets page and excerpt selection when changing document', () => {
    component.selectExcerpt(1);
    component.onCitationMatch({ matchedWords: 4, totalWords: 6, terms: [] });
    component.selectFile('doc-two');

    expect(component.selectedFile()?.filename).toBe(sources[3].filename);
    expect(component.selectedCitationPageIndex()).toBe(0);
    expect(component.selectedCitationIndex()).toBe(0);
    expect(component.selectedCitation()).toBe(sources[3]);
    expect(component.citationMatch()).toBeNull();
  });

  it('closes the dialog when asked', () => {
    component.close();
    expect(close).toHaveBeenCalledOnce();
  });

  it('tracks only the current PDF download when responses arrive out of order', () => {
    const http = TestBed.inject(HttpTestingController);
    TestBed.tick();
    const first = http.expectOne('/api/documents/doc-one/file');
    expect(component.loadingFile()).toBe(true);

    component.selectFile('doc-two');
    TestBed.tick();
    const second = http.expectOne('/api/documents/doc-two/file');
    expect(component.loadingFile()).toBe(true);

    const currentPdf = new Blob(['second PDF'], { type: 'application/pdf' });
    second.flush(currentPdf);
    expect(component.loadingFile()).toBe(false);
    first.flush(new Blob(['first PDF'], { type: 'application/pdf' }));
    expect(component.pdfBlob()).toBe(currentPdf);
    http.verify();
  });
});

describe('ChatCitationsDetail: collection context', () => {
  function render(data: ChatCitationsDetailData) {
    TestBed.configureTestingModule({
      imports: [
        TranslocoTestingModule.forRoot({
          langs: { it: italianTestTranslations },
          translocoConfig: { defaultLang: 'it', availableLangs: ['it'] },
          preloadLangs: true,
        }),
      ],
      providers: [
        { provide: MAT_DIALOG_DATA, useValue: data },
        {
          provide: MatDialogRef,
          useValue: { id: 'context-dialog', close: vi.fn() },
        },
        provideHttpClient(withInterceptors([requestLockInterceptor])),
        provideHttpClientTesting(),
        provideApi({ basePath: '/api' }),
      ],
    });
    TestBed.overrideComponent(ChatCitationsDetail, {
      remove: { imports: [PdfViewer] },
      add: { imports: [PdfViewerStub] },
    });
    const fixture = TestBed.createComponent(ChatCitationsDetail);
    fixture.detectChanges();
    return {
      fixture,
      component: fixture.componentInstance,
      http: TestBed.inject(HttpTestingController),
    };
  }

  it('loads only the linked collection and previews available PDFs without fabricated citations', () => {
    const { fixture, component, http } = render({
      citations: [],
      scope: { kind: 'collection', id: 'collection-a', name: 'Normativa AI' },
    });
    expect(fixture.nativeElement.textContent).toContain(
      'Raccolta: Normativa AI',
    );
    expect(fixture.nativeElement.textContent).toContain(
      'Questa risposta non contiene citazioni documentali.',
    );
    expect(fixture.nativeElement.textContent).toContain(
      'Caricamento dei documenti disponibili',
    );
    http.expectNone('/api/documents');
    http
      .expectOne('/api/collections/collection-a/documents')
      .flush([
        { id: 'available', name: 'AI Act.pdf', collection_id: 'collection-a' },
      ]);
    fixture.detectChanges();
    http
      .expectOne('/api/documents/available/file')
      .flush(new Blob(['PDF'], { type: 'application/pdf' }));
    fixture.detectChanges();

    expect(fixture.nativeElement.textContent).toContain(
      'La disponibilità non indica che siano stati usati o verificati per questa risposta.',
    );
    expect(component.selectedFile()?.filename).toBe('AI Act.pdf');
    expect(component.selectedCitation()).toBeNull();
    expect(component.citationHighlights()).toEqual([]);
    expect(component.citationSearchTexts()).toEqual([]);
    const viewer = fixture.debugElement.query(By.directive(PdfViewerStub))
      .componentInstance as PdfViewerStub;
    expect(viewer.page()).toBe(1);
    expect(viewer.highlights()).toEqual([]);
    expect(viewer.highlightTexts()).toEqual([]);
    expect(fixture.nativeElement.querySelector('.quote-text')).toBeNull();
    http.verify();
  });

  it('shows the same zero and partial text-match feedback beside mobile and desktop excerpts', () => {
    const { fixture, component, http } = render({ citations: sources });
    http
      .expectOne('/api/documents/doc-one/file')
      .flush(new Blob(['PDF'], { type: 'application/pdf' }));
    for (const matchedWords of [0, 12]) {
      component.onCitationMatch({ matchedWords, totalWords: 20, terms: [] });
      fixture.detectChanges();
      const view = fixture.nativeElement as HTMLElement;
      const desktop = view
        .querySelector('.documents-sidebar .match-note')
        ?.textContent?.replace(/\s+/g, ' ')
        .trim();
      const mobile = view
        .querySelector('.mobile-quote .match-note')
        ?.textContent?.replace(/\s+/g, ' ')
        .trim();
      expect(mobile).toBe(desktop);
      expect(mobile).toContain(matchedWords ? '60%' : 'Nessun passaggio');
    }
    component.selectExcerpt(1);
    fixture.detectChanges();
    expect(
      fixture.nativeElement.querySelector('.mobile-quote .match-note'),
    ).toBeNull();
    expect(
      fixture.nativeElement.querySelector('.mobile-quote .match-awaiting'),
    ).not.toBeNull();
    http.verify();
  });

  it('reports scoped failures, retries the same collection and never requests a global fallback', () => {
    const { fixture, component, http } = render({
      citations: [],
      scope: { kind: 'collection', id: 'missing' },
    });
    http
      .expectOne('/api/collections/missing/documents')
      .flush({}, { status: 403, statusText: 'Forbidden' });
    fixture.detectChanges();
    expect(
      fixture.nativeElement.querySelector('[role="alert"]')?.textContent,
    ).toContain('Non è stato possibile caricare');
    expect(component.loadingCatalog()).toBe(false);
    const retry = fixture.nativeElement.querySelector(
      '.catalog-error button',
    ) as HTMLButtonElement;
    retry.click();
    expect(component.loadingCatalog()).toBe(true);
    http.expectOne('/api/collections/missing/documents').flush([]);
    fixture.detectChanges();
    expect(fixture.nativeElement.textContent).toContain(
      'Nessun documento disponibile in questo contesto.',
    );
    expect(component.selectedFile()).toBeNull();
    http.expectNone('/api/documents');
    http.verify();
  });

  it('does not fetch a catalog when the conversation scope is unknown', () => {
    const { fixture, http } = render({ citations: [] });
    expect(fixture.nativeElement.textContent).toContain(
      'Il contesto dei documenti non è disponibile.',
    );
    http.expectNone(() => true);
    http.verify();
  });

  it('requests independent documents only for an explicit independent scope and excludes collection documents', () => {
    const { fixture, component, http } = render({
      citations: [],
      scope: { kind: 'independent' },
    });
    http.expectOne('/api/documents').flush([
      { id: 'independent', name: 'Note.txt', collection_id: null },
      { id: 'other-collection', name: 'Other.pdf', collection_id: 'other' },
    ]);
    fixture.detectChanges();
    expect(component.files().map((file) => file.documentId)).toEqual([
      'independent',
    ]);
    expect(fixture.nativeElement.textContent).toContain(
      'Documenti indipendenti',
    );
    expect(fixture.nativeElement.textContent).toContain(
      "L'anteprima è disponibile per i documenti PDF.",
    );
    http.verify();
  });

  it('preserves cited quotes, pages and highlights independently of the collection catalog', () => {
    const withBounds = {
      ...sources[0],
      bounding_regions: [{ page_number: 11, rects_in: [[1, 2, 3, 4]] }],
    };
    const { fixture, component, http } = render({
      citations: [withBounds, ...sources.slice(1)],
      scope: {
        kind: 'collection',
        id: 'collection-a',
        name: 'Raccolta originale',
      },
    });
    http
      .expectOne('/api/collections/collection-a/documents')
      .flush([{ id: 'available', name: 'Altro.pdf' }]);
    http
      .expectOne('/api/documents/doc-one/file')
      .flush(new Blob(['PDF'], { type: 'application/pdf' }));
    fixture.detectChanges();
    expect(component.selectedCitation()).toBe(withBounds);
    expect(component.citationHighlights()).toEqual([
      expect.objectContaining({ page: 11, x: 1, y: 2, width: 3, height: 4 }),
    ]);
    expect(fixture.nativeElement.textContent).toContain(sources[0].text_quote);
    component.selectView('catalog');
    fixture.detectChanges();
    http
      .expectOne('/api/documents/available/file')
      .flush(new Blob(['Other PDF'], { type: 'application/pdf' }));
    expect(component.selectedCitation()).toBeNull();
    component.selectView('citations');
    fixture.detectChanges();
    expect(component.selectedCitation()).toBe(withBounds);
    expect(component.citationPages().map((page) => page.pageNumber)).toEqual([
      11, 24,
    ]);
    http.verify();
  });
});

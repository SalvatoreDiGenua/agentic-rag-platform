import { provideHttpClient, withInterceptors } from '@angular/common/http';
import {
  HttpTestingController,
  provideHttpClientTesting,
} from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { MAT_DIALOG_DATA, MatDialogRef } from '@angular/material/dialog';
import { requestLockInterceptor } from 'ngx-request-lock';
import { vi } from 'vitest';

import { provideApi } from '../../../../api';
import { ChatCitation } from '../../../../core/models/chat';
import { ChatCitationsDetail } from './chat-citations-detail';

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
      providers: [
        { provide: MAT_DIALOG_DATA, useValue: sources },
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

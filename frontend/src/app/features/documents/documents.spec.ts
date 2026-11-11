import {
  HttpEventType,
  provideHttpClient,
  withInterceptors,
} from '@angular/common/http';
import {
  HttpTestingController,
  provideHttpClientTesting,
} from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { requestLockInterceptor } from 'ngx-request-lock';
import { provideApi } from '../../api';
import { SnackbarService } from '../../shared/services/snackbar';
import { Documents } from './documents';
import { TranslocoTestingModule } from '@jsverse/transloco';
import italianTranslations from '../../../../public/i18n/it.json';

describe('Documents request locks', () => {
  beforeEach(() => {
    TestBed.configureTestingModule({
      imports: [
        TranslocoTestingModule.forRoot({
          langs: { it: italianTranslations },
          translocoConfig: { defaultLang: 'it', availableLangs: ['it'] },
          preloadLangs: true,
        }),
      ],
      providers: [
        provideHttpClient(withInterceptors([requestLockInterceptor])),
        provideHttpClientTesting(),
        provideApi({ basePath: '/api', withCredentials: true }),
        {
          provide: SnackbarService,
          useValue: { success: vi.fn(), warning: vi.fn(), error: vi.fn() },
        },
      ],
    });
  });

  it('locks both upload buttons through transfer and PDF processing', async () => {
    const fixture = TestBed.createComponent(Documents);
    const component = fixture.componentInstance;
    const http = TestBed.inject(HttpTestingController);
    const view: HTMLElement = fixture.nativeElement;
    const uploadButtons = () =>
      Array.from(view.querySelectorAll('button')).filter((button) =>
        button.textContent?.trim().startsWith('Carica'),
      );
    fixture.detectChanges();
    http.expectOne('/api/documents').flush([]);
    await fixture.whenStable();
    fixture.detectChanges();
    expect(uploadButtons().map((button) => button.disabled)).toEqual([
      false,
      false,
    ]);

    const pending = component.uploadFiles([
      new File(['first'], 'first.pdf'),
      new File(['second'], 'second.pdf'),
    ]);
    const request = http.expectOne({
      method: 'POST',
      url: '/api/documents/bulk',
    });
    expect(request.request.reportUploadProgress).toBe(true);
    expect(request.request.reportDownloadProgress).toBe(true);
    expect(request.request.headers.get('Accept')).toBe('application/x-ndjson');
    expect(request.request.withCredentials).toBe(true);
    expect(
      request.request.body.getAll('files').map((file: File) => file.name),
    ).toEqual(['first.pdf', 'second.pdf']);

    request.event({
      type: HttpEventType.UploadProgress,
      loaded: 25,
      total: 100,
    });
    expect(component.uploadProgress()).toBe(25);
    expect(component.uploadPhase()).toBe('uploading');
    request.event({
      type: HttpEventType.UploadProgress,
      loaded: 100,
      total: 100,
    });
    expect(component.uploadPhase()).toBe('processing');
    fixture.detectChanges();
    expect(uploadButtons().map((button) => button.disabled)).toEqual([
      true,
      true,
    ]);
    const progress = view.querySelector('[role="progressbar"]');
    expect(progress?.getAttribute('aria-valuenow')).toBe('0');
    expect(view.textContent).toContain('0 di 2 PDF');

    const first =
      JSON.stringify({
        filename: 'first.pdf',
        document: { document_name: 'first.pdf' },
      }) + '\n';
    const second =
      JSON.stringify({
        filename: 'second.pdf',
        error: 'Invalid PDF file signature.',
      }) + '\n';
    request.event({
      type: HttpEventType.DownloadProgress,
      loaded: first.length + 5,
      partialText: first + second.slice(0, 5),
    });
    fixture.detectChanges();
    expect(progress?.getAttribute('aria-valuenow')).toBe('50');
    expect(view.textContent).toContain('1 di 2 PDF');
    expect(component.isUploading()).toBe(true);

    request.flush(first + second);
    await pending;

    expect(component.isUploading()).toBe(false);
    expect(component.uploadFailures()).toEqual([
      { filename: 'second.pdf', error: 'Invalid PDF file signature.' },
    ]);
    fixture.detectChanges();
    http.expectOne('/api/documents').flush([]);
    await fixture.whenStable();
    fixture.detectChanges();
    expect(uploadButtons().map((button) => button.disabled)).toEqual([
      false,
      false,
    ]);
    http.verify();
  });

  it('uploads to the selected collection and never requests the independent document list', async () => {
    const fixture = TestBed.createComponent(Documents);
    fixture.componentRef.setInput('collectionId', 'collection-A');
    const http = TestBed.inject(HttpTestingController);
    const changed = vi.fn();
    fixture.componentInstance.documentsChanged.subscribe(changed);
    TestBed.tick();
    http.expectOne('/api/collections/collection-A/documents').flush([]);
    http.expectNone('/api/documents');
    const pending = fixture.componentInstance.uploadFiles([
      new File(['pdf'], 'paper.pdf'),
    ]);
    const request = http.expectOne({
      method: 'POST',
      url: '/api/collections/collection-A/documents',
    });
    expect(request.request.body.getAll('files')[0].name).toBe('paper.pdf');
    expect(request.request.headers.get('Accept')).toBe('application/x-ndjson');
    request.flush(
      JSON.stringify({
        filename: 'paper.pdf',
        document: { document_name: 'paper.pdf' },
      }) + '\n',
    );
    await pending;
    expect(changed).toHaveBeenCalledOnce();
    TestBed.tick();
    http.expectOne('/api/collections/collection-A/documents').flush([]);
    await fixture.whenStable();
    http.verify();
  });

  it('locks only the document being deleted and releases the lock on error', async () => {
    const fixture = TestBed.createComponent(Documents);
    const component = fixture.componentInstance;
    const http = TestBed.inject(HttpTestingController);
    const confirm = vi.spyOn(window, 'confirm').mockReturnValue(true);
    const document = {
      id: 'doc-1',
      name: 'first.pdf',
      page_count: 1,
      uploaded_at: null,
    };

    try {
      const pending = component.removeDocument(document);
      const request = http.expectOne({
        method: 'DELETE',
        url: '/api/documents/doc-1',
      });
      expect(component.isDeletingDocument('doc-1')).toBe(true);
      expect(component.isDeletingDocument('doc-2')).toBe(false);
      await component.removeDocument(document);
      http.expectNone({ method: 'DELETE' });

      request.flush(null, { status: 500, statusText: 'Server Error' });
      await pending;
      expect(component.isDeletingDocument('doc-1')).toBe(false);
      http.verify();
    } finally {
      confirm.mockRestore();
    }
  });

  it('shows GraphRAG status and retries only the failed document', async () => {
    const fixture = TestBed.createComponent(Documents);
    const http = TestBed.inject(HttpTestingController);
    const view: HTMLElement = fixture.nativeElement;
    const document = {
      id: 'doc-1',
      name: 'first.pdf',
      page_count: 1,
      uploaded_at: null,
    };
    const failedStatus = {
      document_id: document.id,
      status: 'failed',
      snapshot_available: false,
      ontology_version: '1',
    };

    fixture.detectChanges();
    http
      .expectOne('/api/documents')
      .flush([document, { ...document, id: 'doc-2', name: 'second.pdf' }]);
    await vi.waitFor(() => {
      fixture.detectChanges();
      expect(view.querySelectorAll('app-document-graph-status')).toHaveLength(
        2,
      );
    });
    fixture.detectChanges();
    http.expectOne('/api/knowledge-graph/documents/doc-1').flush(failedStatus);
    http.expectOne('/api/knowledge-graph/documents/doc-2').flush({
      ...failedStatus,
      document_id: 'doc-2',
      status: 'ready',
      snapshot_available: true,
    });
    await fixture.whenStable();

    const rows = view.querySelectorAll('tbody tr');
    expect(rows[0].textContent).toContain('Indicizzazione fallita');
    expect(rows[1].textContent).toContain('Indicizzato');
    expect(rows[1].querySelector('[aria-label^="Riprova"]')).toBeNull();
    const retry = rows[0].querySelector<HTMLButtonElement>(
      '[aria-label^="Riprova"]',
    )!;
    retry.click();
    retry.click();
    const request = http.expectOne({
      method: 'POST',
      url: '/api/knowledge-graph/documents/doc-1/reindex',
    });
    request.flush(null, { status: 500, statusText: 'Server Error' });
    await fixture.whenStable();

    expect(retry.disabled).toBe(false);
    expect(TestBed.inject(SnackbarService).error).toHaveBeenCalled();

    vi.useFakeTimers({
      toFake: ['setTimeout', 'clearTimeout', 'setInterval', 'clearInterval'],
    });
    try {
      retry.click();
      http
        .expectOne({
          method: 'POST',
          url: '/api/knowledge-graph/documents/doc-1/reindex',
        })
        .flush(null, { status: 202, statusText: 'Accepted' });
      await Promise.resolve();
      fixture.detectChanges();
      expect(rows[0].textContent).toContain('Avvio indicizzazione');

      await vi.advanceTimersByTimeAsync(5_000);
      http.expectOne('/api/knowledge-graph/documents/doc-1').flush({
        ...failedStatus,
        status: 'indexing',
      });
      await Promise.resolve();
      fixture.detectChanges();
      expect(rows[0].textContent).toContain('Indicizzazione in corso');

      await vi.advanceTimersByTimeAsync(5_000);
      http.expectOne('/api/knowledge-graph/documents/doc-1').flush({
        ...failedStatus,
        status: 'ready',
        snapshot_available: true,
      });
      await Promise.resolve();
      fixture.detectChanges();
      expect(rows[0].textContent).toContain('Indicizzato');
      expect(rows[0].querySelector('[aria-label^="Riprova"]')).toBeNull();
      http.verify();
    } finally {
      fixture.destroy();
      vi.useRealTimers();
    }
  });
});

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
import { IngestionJob, provideApi } from '../../api';
import { SnackbarService } from '../../shared/services/snackbar';
import { Documents } from './documents';
import { DocumentGraphStatus } from './document-graph-status';
import { TranslocoTestingModule } from '@jsverse/transloco';
import italianTranslations from '../../../../public/i18n/it.json';

const job = (id: string, overrides: Partial<IngestionJob> = {}): IngestionJob =>
  ({
    id,
    filename: `${id}.pdf`,
    collection_id: null,
    document_id: null,
    status: 'pending',
    stage: 'queued',
    completed_units: 0,
    total_units: null,
    attempts: 0,
    revision: `${id}-revision-1`,
    error_code: null,
    error: null,
    retryable: false,
    cancellable: true,
    created_at: '2026-11-12T10:00:00Z',
    updated_at: '2026-11-12T10:00:00Z',
    ...overrides,
  }) as IngestionJob;

describe('Durable document ingestion', () => {
  beforeEach(() =>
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
    }),
  );

  const listUrl = (scope?: string) =>
    `/api/ingestion/jobs${scope ? '?collection_id=' + scope : ''}`;
  async function create(scope?: string, initial: IngestionJob[] = []) {
    const fixture = TestBed.createComponent(Documents);
    fixture.componentRef.setInput('collectionId', scope);
    const component = fixture.componentInstance;
    const http = TestBed.inject(HttpTestingController);
    fixture.detectChanges();
    http
      .expectOne(
        scope ? `/api/collections/${scope}/documents` : '/api/documents',
      )
      .flush([]);
    await vi.waitFor(() => http.expectOne(listUrl(scope)).flush(initial));
    await fixture.whenStable();
    return {
      fixture,
      component,
      http,
      view: fixture.nativeElement as HTMLElement,
    };
  }

  it('pauses polling in hidden views and browser tabs, retaining jobs and refreshing on return', async () => {
    const { fixture, component, http } = await create(undefined, [
      job('retained'),
    ]);
    component.ingestion.refreshJobs();
    const pending = http.expectOne(listUrl());
    fixture.componentRef.setInput('active', false);
    fixture.detectChanges();
    expect(pending.cancelled).toBe(true);
    component.ingestion.refreshJobs();
    http.expectNone(listUrl());
    expect(component.ingestion.jobs()[0].id).toBe('retained');
    fixture.componentRef.setInput('active', true);
    fixture.detectChanges();
    await vi.waitFor(() => http.expectOne(listUrl()).flush([job('retained')]));

    const original = Object.getOwnPropertyDescriptor(
      document,
      'visibilityState',
    );
    try {
      Object.defineProperty(document, 'visibilityState', {
        configurable: true,
        value: 'hidden',
      });
      document.dispatchEvent(new Event('visibilitychange'));
      fixture.detectChanges();
      component.ingestion.refreshJobs();
      http.expectNone(listUrl());
      expect(component.ingestion.jobs()[0].id).toBe('retained');
      Object.defineProperty(document, 'visibilityState', {
        configurable: true,
        value: 'visible',
      });
      document.dispatchEvent(new Event('visibilitychange'));
      fixture.detectChanges();
      await vi.waitFor(() =>
        http.expectOne(listUrl()).flush([job('retained')]),
      );
    } finally {
      if (original)
        Object.defineProperty(document, 'visibilityState', original);
      else Reflect.deleteProperty(document, 'visibilityState');
      document.dispatchEvent(new Event('visibilitychange'));
    }
    fixture.destroy();
  });

  it('collapses completed job history, preserves native toggles and opens jobs needing attention', async () => {
    const cancelled = job('terminal', {
      status: 'cancelled' as IngestionJob['status'],
      cancellable: false,
    });
    const { fixture, component, http, view } = await create(undefined, [
      cancelled,
    ]);
    const details = view.querySelector('details')!;
    expect(details).not.toBeNull();
    expect(details.open).toBe(false);
    expect(details.querySelector('summary')?.textContent).toContain('1');
    details.open = true;
    component.ingestion.refreshJobs();
    http.expectOne(listUrl()).flush([cancelled]);
    fixture.detectChanges();
    expect(details.open).toBe(true);
    component.ingestion.refreshJobs();
    http.expectOne(listUrl()).flush([
      job('terminal', {
        status: 'ready' as IngestionJob['status'],
        cancellable: false,
        document_id: 'terminal',
      }),
    ]);
    fixture.detectChanges();
    http.expectOne('/api/documents').flush([]);
    await fixture.whenStable();
    // The attention state stays false, so the user may keep terminal history open.
    expect(details.open).toBe(true);
    details.open = false;
    component.ingestion.refreshJobs();
    http.expectOne(listUrl()).flush([
      job('terminal', {
        status: 'failed' as IngestionJob['status'],
        cancellable: false,
      }),
    ]);
    fixture.detectChanges();
    expect(details.open).toBe(true);
    component.ingestion.refreshJobs();
    http.expectOne(listUrl()).flush([job('terminal')]);
    fixture.detectChanges();
    expect(details.open).toBe(true);
    component.ingestion.refreshJobs();
    http.expectOne(listUrl()).flush([
      job('terminal', {
        status: 'ready' as IngestionJob['status'],
        document_id: 'terminal',
        cancellable: false,
      }),
    ]);
    fixture.detectChanges();
    http.expectOne('/api/documents').flush([]);
    await fixture.whenStable();
    expect(details.open).toBe(false);
    component.ingestion.refreshJobs();
    http.expectOne(listUrl()).flush([cancelled]);
    fixture.detectChanges();
    expect(details.open).toBe(false);
    component.ingestion.refreshJobs();
    http
      .expectOne(listUrl())
      .flush({}, { status: 503, statusText: 'Unavailable' });
    fixture.detectChanges();
    expect(details.open).toBe(true);
    fixture.destroy();
    http.verify();
  });

  it('reports actual byte transfer and unlocks browsing after 202 while the large first PDF remains queued', async () => {
    const { fixture, component, http, view } = await create();
    const pending = component.ingestion.uploadFiles([
      new File(['large'], 'first.pdf'),
      new File(['second'], 'second.pdf'),
    ]);
    const request = http.expectOne({
      method: 'POST',
      url: '/api/ingestion/jobs',
    });
    expect(request.request.withCredentials).toBe(true);
    expect(
      request.request.body.getAll('files').map((file: File) => file.name),
    ).toEqual(['first.pdf', 'second.pdf']);
    expect(request.request.body.getAll('idempotency_keys')).toHaveLength(2);
    request.event({
      type: HttpEventType.UploadProgress,
      loaded: 25,
      total: 100,
    });
    fixture.detectChanges();
    expect(
      view.querySelector('[role="progressbar"]')?.getAttribute('aria-valuenow'),
    ).toBe('25');
    request.event({ type: HttpEventType.UploadProgress, loaded: 30 });
    fixture.detectChanges();
    expect(
      view.querySelector('[role="progressbar"]')?.getAttribute('aria-valuenow'),
    ).toBeNull();
    request.event({
      type: HttpEventType.UploadProgress,
      loaded: 100,
      total: 100,
    });
    fixture.detectChanges();
    expect(
      view.querySelector('[role="progressbar"]')?.getAttribute('aria-valuenow'),
    ).toBe('100');
    expect(component.ingestion.uploadPhase()).toBe('accepting');
    expect(component.ingestion.jobs()).toEqual([]);
    request.flush(
      {
        items: [
          { filename: 'first.pdf', job: job('first') },
          { filename: 'second.pdf', job: job('second') },
        ],
      },
      { status: 202, statusText: 'Accepted' },
    );
    await pending;
    http.expectOne(listUrl()).flush([job('first'), job('second')]);
    fixture.detectChanges();
    expect(component.ingestion.isUploading()).toBe(false);
    expect(view.querySelectorAll('[data-job-id]')).toHaveLength(2);
    expect(
      view
        .querySelector('[data-job-id="first"] [role="progressbar"]')
        ?.getAttribute('aria-valuenow'),
    ).toBeNull();
    expect(
      view.querySelector<HTMLButtonElement>('header button')?.disabled,
    ).toBe(false);
    fixture.destroy();
    http.verify();
  });

  it('keeps valid accepted files when another PDF is rejected and validates the per-file 20 MiB bound', async () => {
    const { fixture, component, http } = await create();
    const huge = new File(['x'], 'too-big.pdf');
    Object.defineProperty(huge, 'size', { value: 20 * 1024 * 1024 + 1 });
    await component.ingestion.uploadFiles([huge]);
    http.expectNone({ method: 'POST' });
    expect(TestBed.inject(SnackbarService).warning).toHaveBeenCalled();
    const pending = component.ingestion.uploadFiles([
      new File(['%PDF'], 'valid.pdf'),
      new File(['broken'], 'invalid.pdf'),
    ]);
    http.expectOne({ method: 'POST' }).flush({
      items: [
        { filename: 'valid.pdf', job: job('valid') },
        {
          filename: 'invalid.pdf',
          job: null,
          error_code: 'invalid_pdf',
          error: 'Invalid PDF signature',
        },
      ],
    });
    await pending;
    http.expectOne(listUrl()).flush([job('valid')]);
    expect(component.ingestion.jobs().map((value) => value.id)).toEqual([
      'valid',
    ]);
    expect(component.ingestion.uploadFailures()).toEqual([
      { filename: 'invalid.pdf', error: 'Invalid PDF signature' },
    ]);
    fixture.destroy();
    http.verify();
  });

  it('retains keys after an uncertain response and scopes a reused File to a different key', async () => {
    const { fixture, component, http } = await create();
    const file = new File(['pdf'], 'same.pdf');
    const first = component.ingestion.uploadFiles([file]);
    const request = http.expectOne({ method: 'POST' });
    const keys = request.request.body.getAll('idempotency_keys');
    request.flush({}, { status: 503, statusText: 'Unavailable' });
    await first;
    http.expectOne(listUrl()).flush([job('accepted-before-loss')]);
    expect(component.ingestion.canRetrySubmission()).toBe(true);
    component.ingestion.retrySubmission();
    component.ingestion.retrySubmission();
    const retry = http.expectOne({ method: 'POST' });
    expect(retry.request.body.getAll('idempotency_keys')).toEqual(keys);
    retry.flush({
      items: [{ filename: 'same.pdf', job: job('accepted-before-loss') }],
    });
    await fixture.whenStable();
    http.expectOne(listUrl()).flush([job('accepted-before-loss')]);
    fixture.componentRef.setInput('collectionId', 'collection-A');
    fixture.detectChanges();
    http.expectOne('/api/collections/collection-A/documents').flush([]);
    await vi.waitFor(() => http.expectOne(listUrl('collection-A')).flush([]));
    const secondScope = component.ingestion.uploadFiles([file]);
    const scoped = http.expectOne({
      method: 'POST',
      url: listUrl('collection-A'),
    });
    expect(scoped.request.body.getAll('idempotency_keys')).not.toEqual(keys);
    scoped.flush({
      items: [
        {
          filename: 'same.pdf',
          job: job('scoped', { collection_id: 'collection-A' }),
        },
      ],
    });
    await secondScope;
    http
      .expectOne(listUrl('collection-A'))
      .flush([job('scoped', { collection_id: 'collection-A' })]);
    fixture.destroy();
    http.verify();
  });

  it('discovers persisted jobs on reload and cancels obsolete scope polling', async () => {
    const { fixture, component, http } = await create('collection-A', [
      job('A', { collection_id: 'collection-A' }),
    ]);
    expect(component.ingestion.jobs()[0].id).toBe('A');
    component.ingestion.refreshJobs();
    const obsolete = http.expectOne(listUrl('collection-A'));
    fixture.componentRef.setInput('collectionId', undefined);
    fixture.detectChanges();
    expect(obsolete.cancelled).toBe(true);
    http.expectOne('/api/documents').flush([]);
    await vi.waitFor(() =>
      http.expectOne(listUrl()).flush([job('independent')]),
    );
    expect(component.ingestion.jobs().map((value) => value.id)).toEqual([
      'independent',
    ]);
    fixture.destroy();
    http.verify({ ignoreCancelled: true });
  });

  it('keeps a completed document available while a sibling still processes and retains rows through a status error', async () => {
    const { fixture, component, http } = await create(undefined, [
      job('first'),
      job('second'),
    ]);
    const ready = job('second', {
      status: 'ready' as IngestionJob['status'],
      stage: 'complete' as IngestionJob['stage'],
      document_id: 'second',
      cancellable: false,
    });
    component.ingestion.refreshJobs();
    http.expectOne(listUrl()).flush([
      job('first', {
        stage: 'embedding' as IngestionJob['stage'],
        completed_units: 8,
        total_units: 16,
      }),
      ready,
    ]);
    fixture.detectChanges();
    http
      .expectOne('/api/documents')
      .flush([{ id: 'second', name: 'second.pdf', page_count: 1 }]);
    await fixture.whenStable();
    http.expectOne('/api/knowledge-graph/documents/second').flush({
      document_id: 'second',
      status: 'not_indexed',
      snapshot_available: false,
      ontology_version: 'generic',
      can_reindex: false,
    });
    expect(component.filteredDocuments()[0].id).toBe('second');
    expect(component.ingestion.jobProgress(component.ingestion.jobs()[0])).toBe(
      50,
    );
    component.ingestion.refreshJobs();
    http
      .expectOne(listUrl())
      .flush({}, { status: 503, statusText: 'Unavailable' });
    expect(component.ingestion.jobs()).toHaveLength(2);
    expect(component.ingestion.jobsError()).toBeTruthy();
    component.ingestion.refreshJobs();
    http.expectOne(listUrl()).flush([job('first'), ready]);
    expect(component.ingestion.jobsError()).toBe('');
    fixture.destroy();
    http.verify();
  });

  it('retries one failed revision once and cancels only its sibling, including a ready cancellation race', async () => {
    const failed = job('failed', {
      status: 'failed' as IngestionJob['status'],
      retryable: true,
      cancellable: false,
    });
    const sibling = job('sibling');
    const { fixture, component, http } = await create(undefined, [
      failed,
      sibling,
    ]);
    const retry = component.ingestion.recoverJob(failed, 'retry');
    await component.ingestion.recoverJob(failed, 'retry');
    const request = http.expectOne({
      method: 'POST',
      url: '/api/ingestion/jobs/failed/retry',
    });
    request.flush(job('failed', { revision: 'revision-2' }));
    await retry;
    expect(
      component.ingestion.jobs().find((value) => value.id === 'failed')
        ?.revision,
    ).toBe('revision-2');
    http
      .expectOne(listUrl())
      .flush([job('failed', { revision: 'revision-2' }), sibling]);
    const cancel = component.ingestion.recoverJob(sibling, 'cancel');
    http
      .expectOne({ method: 'POST', url: '/api/ingestion/jobs/sibling/cancel' })
      .flush(
        job('sibling', {
          status: 'ready' as IngestionJob['status'],
          document_id: 'sibling',
          cancellable: false,
        }),
      );
    await cancel;
    expect(TestBed.inject(SnackbarService).success).toHaveBeenCalled();
    fixture.detectChanges();
    http.expectOne('/api/documents').flush([]);
    http.expectOne(listUrl()).flush([
      job('failed', { revision: 'revision-2' }),
      job('sibling', {
        status: 'ready' as IngestionJob['status'],
        cancellable: false,
      }),
    ]);
    fixture.destroy();
    http.verify();
  });

  it.each(['response', 'error'])(
    'rejects a stale list %s after an action and retains rows after retry failure',
    async (outdated) => {
      const failed = job('failed', {
        status: 'failed' as IngestionJob['status'],
        retryable: true,
      });
      const { fixture, component, http } = await create(undefined, [failed]);
      component.ingestion.refreshJobs();
      const old = http.expectOne(listUrl());
      const retry = component.ingestion.recoverJob(failed, 'retry');
      http
        .expectOne({ method: 'POST' })
        .flush(job('failed', { revision: 'new-revision' }));
      await retry;
      if (outdated === 'error') {
        old.flush({}, { status: 503, statusText: 'Unavailable' });
      } else {
        old.flush([failed]);
      }
      expect(component.ingestion.jobs()[0].revision).toBe('new-revision');
      expect(component.ingestion.jobsError()).toBe('');
      component.ingestion.refreshJobs();
      http.expectOne(listUrl()).flush([failed]);
      const rejection = component.ingestion.recoverJob(failed, 'retry');
      http
        .expectOne({ method: 'POST' })
        .flush({}, { status: 429, statusText: 'Capacity full' });
      await rejection;
      http.expectOne(listUrl()).flush([failed]);
      expect(component.ingestion.jobActionErrors()['failed']).toBeTruthy();
      expect(component.ingestion.jobs()[0].id).toBe('failed');
      fixture.destroy();
      http.verify();
    },
  );

  it('locks only the document being deleted and releases the lock on error', async () => {
    const { fixture, component, http } = await create();
    const confirm = vi.spyOn(window, 'confirm').mockReturnValue(true);
    const pending = component.removeDocument({
      id: 'doc-1',
      name: 'first.pdf',
      page_count: 1,
      uploaded_at: null,
    });
    const request = http.expectOne({
      method: 'DELETE',
      url: '/api/documents/doc-1',
    });
    expect(component.isDeletingDocument('doc-1')).toBe(true);
    expect(component.isDeletingDocument('doc-2')).toBe(false);
    await component.removeDocument({
      id: 'doc-1',
      name: 'first.pdf',
      page_count: 1,
      uploaded_at: null,
    });
    request.flush(null, { status: 500, statusText: 'Server Error' });
    await pending;
    expect(component.isDeletingDocument('doc-1')).toBe(false);
    confirm.mockRestore();
    fixture.destroy();
    http.verify();
  });

  async function graph(scope?: string) {
    const fixture = TestBed.createComponent(DocumentGraphStatus);
    fixture.componentRef.setInput('documentId', 'doc-1');
    fixture.componentRef.setInput('documentName', 'first.pdf');
    fixture.componentRef.setInput('collectionId', scope);
    fixture.detectChanges();
    const http = TestBed.inject(HttpTestingController);
    return {
      fixture,
      http,
      view: fixture.nativeElement as HTMLElement,
      url:
        '/api/knowledge-graph/documents/doc-1' +
        (scope ? '?collection_id=' + scope : ''),
    };
  }

  it('offers no processing retry for independent documents and separates status refresh', async () => {
    const { fixture, http, view, url } = await graph();
    http.expectOne(url).flush({
      document_id: 'doc-1',
      status: 'failed',
      snapshot_available: false,
      ontology_version: 'generic',
      can_reindex: false,
    });
    fixture.detectChanges();
    expect(view.querySelector('[aria-label^="Riprova"]')).toBeNull();
    view.querySelector<HTMLButtonElement>('button')!.click();
    http.expectOne(url).flush({
      document_id: 'doc-1',
      status: 'ready',
      snapshot_available: true,
      ontology_version: 'generic',
    });
    fixture.detectChanges();
    expect(view.textContent).toContain('Indicizzato');
    fixture.destroy();
    http.verify();
  });

  it('automatically resumes graph polling after an error and refreshes when the collection revision changes', async () => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });
    const { fixture, http, view, url } = await graph('collection-A');
    try {
      const active = {
        document_id: 'doc-1',
        status: 'indexing',
        attempt_id: 'first',
        snapshot_available: false,
        ontology_version: '1',
        completed_chunks: 2,
        total_chunks: 10,
      };
      http.expectOne(url).flush(active);
      fixture.detectChanges();
      await vi.advanceTimersByTimeAsync(5000);
      http.expectOne(url).flush({}, { status: 503, statusText: 'Unavailable' });
      fixture.detectChanges();
      expect(view.textContent).toContain('Indicizzazione in corso');
      expect(view.textContent).toContain('2 / 10');
      await vi.advanceTimersByTimeAsync(5000);
      http
        .expectOne(url)
        .flush({ ...active, status: 'ready', snapshot_available: true });
      fixture.detectChanges();
      expect(view.textContent).toContain('Indicizzato');
      fixture.componentRef.setInput('refreshKey', 'new-collection-revision');
      fixture.detectChanges();
      http.expectOne(url).flush({
        ...active,
        status: 'queued',
        ontology_version: '2',
        attempt_id: 'second',
        completed_chunks: 0,
      });
      fixture.detectChanges();
      expect(view.textContent).toContain('In coda');
      fixture.destroy();
      await vi.advanceTimersByTimeAsync(30000);
      http.expectNone(url);
      http.verify();
    } finally {
      fixture.destroy();
      vi.useRealTimers();
    }
  });

  it('retains graph status through an error, acknowledges the new attempt and labels collection-wide recovery honestly', async () => {
    const { fixture, http, view, url } = await graph('collection-A');
    const failed = {
      document_id: 'doc-1',
      status: 'failed',
      attempt_id: 'old',
      snapshot_available: true,
      ontology_version: '1',
      can_reindex: true,
      reindex_scope: 'collection',
    };
    http.expectOne(url).flush(failed);
    fixture.detectChanges();
    const retry = view.querySelector<HTMLButtonElement>(
      '[aria-label^="Riprova"]',
    )!;
    expect(retry.textContent).toContain('raccolta');
    retry.click();
    retry.click();
    const post = http.expectOne(
      (request) =>
        request.method === 'POST' && request.url.endsWith('/reindex'),
    );
    expect(post.request.params.get('collection_id')).toBe('collection-A');
    expect(post.request.params.get('force')).toBe('false');
    post.flush(null, { status: 202, statusText: 'Accepted' });
    await Promise.resolve();
    http.expectOne(url).flush(failed);
    fixture.detectChanges();
    expect(view.textContent).toContain('Avvio indicizzazione');
    view.querySelector<HTMLButtonElement>('[aria-label^="Aggiorna"]')!.click();
    http.expectOne(url).flush({
      ...failed,
      status: 'queued',
      attempt_id: 'new',
      completed_chunks: 10,
      total_chunks: 10,
    });
    fixture.detectChanges();
    expect(view.textContent).toContain('In coda');
    expect(view.textContent).toContain('10 / 10');
    expect(view.textContent).toContain('pubblicazione');
    view.querySelector<HTMLButtonElement>('[aria-label^="Aggiorna"]')!.click();
    http.expectOne(url).flush({}, { status: 503, statusText: 'Unavailable' });
    fixture.detectChanges();
    expect(view.textContent).toContain('In coda');
    view.querySelector<HTMLButtonElement>('[aria-label^="Aggiorna"]')!.click();
    http
      .expectOne(url)
      .flush({ ...failed, status: 'ready', attempt_id: 'new' });
    fixture.detectChanges();
    expect(view.textContent).toContain('Indicizzato');
    fixture.destroy();
    http.verify();
  });
});

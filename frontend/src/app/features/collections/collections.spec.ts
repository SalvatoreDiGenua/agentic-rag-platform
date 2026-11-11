import { provideHttpClient, withInterceptors } from '@angular/common/http';
import {
  HttpTestingController,
  provideHttpClientTesting,
} from '@angular/common/http/testing';
import { signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { provideRouter, Router } from '@angular/router';
import { TranslocoTestingModule } from '@jsverse/transloco';
import { requestLockInterceptor } from 'ngx-request-lock';
import {
  Collection,
  CollectionNameSourceEnum,
  CollectionMetadataStatusEnum,
  CollectionOntologyStatusEnum,
  CollectionReindexStatusEnum,
  provideApi,
} from '../../api';
import { ChatHistoryStore } from '../../shared/services/chat-history-store';
import { SnackbarService } from '../../shared/services/snackbar';
import { Collections } from './collections';

const collection: Collection = {
  id: 'collection-A',
  name: 'Energy',
  description: 'Energy research',
  keywords: ['energy'],
  name_source: CollectionNameSourceEnum.Automatic,
  manual_fields: [],
  metadata_status: CollectionMetadataStatusEnum.Ready,
  metadata_error: null,
  ontology_status: CollectionOntologyStatusEnum.Idle,
  ontology_error: null,
  reindex_status: CollectionReindexStatusEnum.Idle,
  reindex_error: null,
  active_ontology_id: null,
  document_count: 2,
  created_at: '2026-11-11T10:00:00Z',
  updated_at: '2026-11-11T10:00:00Z',
};

describe('Smart Collections', () => {
  beforeEach(() =>
    TestBed.configureTestingModule({
      imports: [
        TranslocoTestingModule.forRoot({
          langs: {
            en: {
              collections: {
                title: 'Collections',
                independent: 'Independent documents',
              },
            },
          },
          translocoConfig: {
            defaultLang: 'en',
            availableLangs: ['en'],
            missingHandler: { logMissingKey: false },
          },
          preloadLangs: true,
        }),
      ],
      providers: [
        provideRouter([]),
        provideHttpClient(withInterceptors([requestLockInterceptor])),
        provideHttpClientTesting(),
        provideApi({ basePath: '/api' }),
        {
          provide: ChatHistoryStore,
          useValue: { collectionId: signal<string | undefined>(undefined) },
        },
        {
          provide: SnackbarService,
          useValue: { success: vi.fn(), error: vi.fn() },
        },
      ],
    }),
  );

  async function createDetail() {
    TestBed.overrideComponent(Collections, { set: { template: '' } });
    const fixture = TestBed.createComponent(Collections);
    fixture.componentRef.setInput('collection_id', collection.id);
    TestBed.tick();
    const http = TestBed.inject(HttpTestingController);
    http.expectOne('/api/collections/collection-A').flush(collection);
    http.expectOne('/api/collections/collection-A/ontologies').flush([]);
    await fixture.whenStable();
    return { fixture, component: fixture.componentInstance, http };
  }

  it('lists collections and retains the independent document workspace', async () => {
    const fixture = TestBed.createComponent(Collections);
    TestBed.tick();
    const http = TestBed.inject(HttpTestingController);
    http.expectOne('/api/collections').flush([collection]);
    await fixture.whenStable();
    const view = fixture.nativeElement as HTMLElement;
    expect(view.textContent).toContain('Energy');
    expect(
      view.querySelector('a[href="/shell/documents"]')?.textContent,
    ).toContain('Independent documents');
    expect(
      view.querySelector('a[href="/shell/collections/collection-A"]'),
    ).not.toBeNull();
    http.verify();
  });

  it('creates a collection with an optional generated name and prevents duplicate requests', async () => {
    TestBed.overrideComponent(Collections, { set: { template: '' } });
    const fixture = TestBed.createComponent(Collections);
    TestBed.tick();
    const http = TestBed.inject(HttpTestingController);
    http.expectOne('/api/collections').flush([]);
    const component = fixture.componentInstance;
    component.startCreate();
    component.form.patchValue({ keywords: 'energy, energy, storage' });
    const navigate = vi
      .spyOn(TestBed.inject(Router), 'navigate')
      .mockResolvedValue(true);
    const first = component.saveMetadata();
    const request = http.expectOne({ method: 'POST', url: '/api/collections' });
    expect(request.request.body).toEqual({
      description: '',
      keywords: ['energy', 'storage'],
    });
    expect(component.pending()).toBe(true);
    await component.saveMetadata();
    http.expectNone({ method: 'POST' });
    request.flush(collection);
    await first;
    expect(component.pending()).toBe(false);
    expect(navigate).toHaveBeenCalledWith([
      '/shell/collections',
      collection.id,
    ]);
    fixture.destroy();
    http.verify({ ignoreCancelled: true });
  });

  it('updates only changed metadata so an automatic name remains automatic', async () => {
    const { fixture, component, http } = await createDetail();
    component.form.controls.description.setValue('New description');
    component.form.controls.description.markAsDirty();
    const pending = component.saveMetadata();
    const request = http.expectOne({
      method: 'PATCH',
      url: '/api/collections/collection-A',
    });
    expect(request.request.body).toEqual({ description: 'New description' });
    request.flush({ ...collection, description: 'New description' });
    await pending;
    fixture.destroy();
    http.verify({ ignoreCancelled: true });
  });

  it('shows errors, releases locks and preserves unsaved metadata after a failed request', async () => {
    const { fixture, component, http } = await createDetail();
    component.form.controls.name.setValue('My name');
    component.form.controls.name.markAsDirty();
    const pending = component.saveMetadata();
    http
      .expectOne({ method: 'PATCH' })
      .flush(
        { detail: 'Try again' },
        { status: 503, statusText: 'Unavailable' },
      );
    await pending;
    expect(component.pending()).toBe(false);
    expect(component.actionError()).toBeTruthy();
    expect(component.form.controls.name.value).toBe('My name');
    expect(TestBed.inject(SnackbarService).error).toHaveBeenCalledOnce();
    fixture.destroy();
    http.verify();
  });

  it('queues ontology generation and exposes persisted asynchronous states', async () => {
    const { fixture, component, http } = await createDetail();
    component.propose();
    const request = http.expectOne({
      method: 'POST',
      url: '/api/collections/collection-A/ontologies/propose',
    });
    expect(component.pending()).toBe(true);
    request.flush({ ...collection, ontology_status: 'pending' });
    await Promise.resolve();
    TestBed.tick();
    http
      .expectOne('/api/collections/collection-A')
      .flush({ ...collection, ontology_status: 'pending' });
    http.expectOne('/api/collections/collection-A/ontologies').flush([]);
    await fixture.whenStable();
    expect(component.collection()?.ontology_status).toBe('pending');
    expect(component.busy('processing')).toBe(true);
    expect(component.busy('failed')).toBe(false);
    fixture.destroy();
    http.verify();
  });

  it('saves validated structured schema before requesting approval', async () => {
    const { fixture, component, http } = await createDetail();
    const schema = {
      domain_name: 'Energy',
      classes: [{ id: 'Device', label: 'Device' }],
      relations: [],
    };
    component.ontologies.reload();
    TestBed.tick();
    http.expectOne('/api/collections/collection-A/ontologies').flush([
      {
        id: 'ontology-1',
        collection_id: collection.id,
        version: 1,
        status: 'draft',
        schema_json: schema,
      },
    ]);
    await fixture.whenStable();
    const pending = component.saveOntology({ schema, approve: true });
    const patch = http.expectOne({
      method: 'PATCH',
      url: '/api/collections/collection-A/ontologies/ontology-1',
    });
    expect(patch.request.body).toEqual(schema);
    http.expectNone({ method: 'POST' });
    patch.flush({ id: 'ontology-1', schema_json: schema });
    await Promise.resolve();
    await Promise.resolve();
    http
      .expectOne({
        method: 'POST',
        url: '/api/collections/collection-A/ontologies/ontology-1/approve',
      })
      .flush({ ...collection, active_ontology_id: 'ontology-1' });
    await pending;
    fixture.destroy();
    http.verify({ ignoreCancelled: true });
  });

  it('requires confirmation before deleting documents and conversations with their collection', async () => {
    const { fixture, component, http } = await createDetail();
    const confirm = vi.spyOn(window, 'confirm').mockReturnValue(false);
    await component.remove(collection);
    http.expectNone({ method: 'DELETE' });
    confirm.mockRestore();
    fixture.destroy();
    http.verify();
  });

  it('leaves the deleted collection before reloading its former detail', async () => {
    const { fixture, component, http } = await createDetail();
    const confirm = vi.spyOn(window, 'confirm').mockReturnValue(true);
    const navigate = vi
      .spyOn(TestBed.inject(Router), 'navigate')
      .mockResolvedValue(true);
    const pending = component.remove(collection);
    http
      .expectOne({ method: 'DELETE', url: '/api/collections/collection-A' })
      .flush(true);
    await pending;
    expect(navigate).toHaveBeenCalledWith(['/shell/collections']);
    TestBed.tick();
    http.expectNone({ method: 'GET' });
    confirm.mockRestore();
    fixture.destroy();
    http.verify();
  });
});

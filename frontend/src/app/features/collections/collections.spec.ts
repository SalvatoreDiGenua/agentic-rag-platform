import { provideHttpClient, withInterceptors } from '@angular/common/http';
import {
  HttpTestingController,
  provideHttpClientTesting,
} from '@angular/common/http/testing';
import { Component, input, output, signal } from '@angular/core';
import { MatDialog } from '@angular/material/dialog';
import { of } from 'rxjs';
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
import { Documents } from '../documents/documents';
import { KnowledgeMapDialog } from './knowledge-map/knowledge-map-dialog';

@Component({ selector: 'app-documents', template: '' })
class DocumentsStub {
  readonly active = input(true);
  readonly collectionId = input<string>();
  readonly graphRefreshKey = input<string>();
  readonly documentsChanged = output<void>();
}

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
  const dialog = { open: vi.fn(() => ({ afterClosed: () => of('stay') })) };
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
        { provide: MatDialog, useValue: dialog },
        provideRouter([]),
        provideHttpClient(withInterceptors([requestLockInterceptor])),
        provideHttpClientTesting(),
        provideApi({ basePath: '/api' }),
        {
          provide: ChatHistoryStore,
          useValue: {
            collectionId: signal<string | undefined>(undefined),
            refresh: vi.fn(),
          },
        },
        {
          provide: SnackbarService,
          useValue: { success: vi.fn(), error: vi.fn() },
        },
      ],
    }),
  );

  async function createEditor() {
    TestBed.overrideComponent(Collections, {
      set: {
        template: `@if (ontology(); as proposal) { <app-ontology-editor [schema]="proposal.schema_json" [proposalId]="proposal.id" [editable]="proposal.status === 'draft'" [pending]="pending()" /> }`,
      },
    });
    const fixture = TestBed.createComponent(Collections);
    fixture.componentRef.setInput('collection_id', collection.id);
    TestBed.tick();
    const http = TestBed.inject(HttpTestingController);
    http.expectOne('/api/collections/collection-A').flush(collection);
    const versions = [1, 2].map((version) => ({
      id: `ontology-${version}`,
      version,
      status: 'draft',
      schema_json: {
        domain_name: `Version ${version}`,
        classes: [{ id: 'Device', label: 'Device' }],
        relations: [],
      },
    }));
    http.expectOne('/api/collections/collection-A/ontologies').flush(versions);
    await fixture.whenStable();
    const component = fixture.componentInstance;
    const editor = component.editor()!;
    editor.form.controls.domain_name.setValue('My edited version');
    editor.form.markAsDirty();
    return { fixture, component, editor, http };
  }

  it('keeps version and edits on stay, and switches only on discard', async () => {
    const { fixture, component, editor, http } = await createEditor();
    const target = document.createElement('select');
    target.add(new Option('One', 'ontology-1'));
    target.add(new Option('Two', 'ontology-2'));
    target.value = 'ontology-2';
    dialog.open.mockReturnValueOnce({ afterClosed: () => of('stay') });
    await component.selectVersion({ target } as unknown as Event);
    expect(target.value).toBe('ontology-1');
    expect(component.ontology()?.id).toBe('ontology-1');
    expect(editor.form.controls.domain_name.value).toBe('My edited version');
    target.value = 'ontology-2';
    dialog.open.mockReturnValueOnce({ afterClosed: () => of('discard') });
    await component.selectVersion({ target } as unknown as Event);
    await fixture.whenStable();
    expect(component.ontology()?.id).toBe('ontology-2');
    expect(editor.form.controls.domain_name.value).toBe('Version 2');
    fixture.destroy();
    http.verify();
  });

  it('keeps the displayed dirty version when background generation prepends a newer proposal', async () => {
    const { fixture, component, editor, http } = await createEditor();
    component.ontologies.reload();
    TestBed.tick();
    http.expectOne('/api/collections/collection-A/ontologies').flush(
      [3, 1, 2].map((version) => ({
        id: `ontology-${version}`,
        version,
        status: 'draft',
        schema_json: {
          domain_name: `Version ${version}`,
          classes: [{ id: 'Device', label: 'Device' }],
          relations: [],
        },
      })),
    );
    await fixture.whenStable();
    expect(component.ontology()?.id).toBe('ontology-1');
    expect(editor.form.controls.domain_name.value).toBe('My edited version');
    expect(editor.form.dirty).toBe(true);
    fixture.destroy();
    http.verify();
  });

  it('retains the same dirty ontology editor when visiting documents and returning to its tab', async () => {
    TestBed.overrideComponent(Collections, {
      remove: { imports: [Documents] },
      add: { imports: [DocumentsStub] },
    });
    const fixture = TestBed.createComponent(Collections);
    fixture.componentRef.setInput('collection_id', collection.id);
    fixture.detectChanges();
    const http = TestBed.inject(HttpTestingController);
    http.expectOne('/api/collections/collection-A').flush(collection);
    http.expectOne('/api/collections/collection-A/ontologies').flush([
      {
        id: 'draft',
        version: 1,
        status: 'draft',
        schema_json: {
          domain_name: 'Energy',
          classes: [{ id: 'Device', label: 'Device' }],
          relations: [],
        },
      },
    ]);
    await fixture.whenStable();
    fixture.nativeElement.querySelectorAll('[role="tab"]')[2].click();
    fixture.detectChanges();
    await fixture.whenStable();
    fixture.detectChanges();
    const editor = fixture.componentInstance.editor()!;
    editor.form.controls.domain_name.setValue('Keep this draft');
    editor.form.markAsDirty();
    fixture.nativeElement.querySelectorAll('[role="tab"]')[0].click();
    fixture.detectChanges();
    await fixture.whenStable();
    fixture.nativeElement.querySelectorAll('[role="tab"]')[2].click();
    fixture.detectChanges();
    await fixture.whenStable();
    expect(fixture.componentInstance.editor()).toBe(editor);
    expect(editor.form.controls.domain_name.value).toBe('Keep this draft');
    expect(editor.form.dirty).toBe(true);
    fixture.destroy();
    http.verify();
  });

  it('keeps edits after failed save and permits route exit only after successful save', async () => {
    const { fixture, component, editor, http } = await createEditor();
    dialog.open.mockReturnValue({ afterClosed: () => of('save') });
    const failed = component.confirmPendingChanges();
    await Promise.resolve();
    http
      .expectOne({ method: 'PATCH' })
      .flush(
        { detail: 'Unavailable' },
        { status: 503, statusText: 'Unavailable' },
      );
    expect(await failed).toBe(false);
    expect(editor.form.dirty).toBe(true);
    expect(editor.form.controls.domain_name.value).toBe('My edited version');
    const saved = component.confirmPendingChanges();
    await Promise.resolve();
    http.expectOne({ method: 'PATCH' }).flush({ id: 'ontology-1' });
    expect(await saved).toBe(true);
    expect(editor.form.dirty).toBe(false);
    fixture.destroy();
    http.verify({ ignoreCancelled: true });
  });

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

  it('opens the read-only knowledge map with immutable loaded collection scope even without approval', async () => {
    const { fixture, component, http } = await createDetail();
    component.openKnowledgeMap();
    expect(dialog.open).toHaveBeenCalledWith(
      KnowledgeMapDialog,
      expect.objectContaining({
        data: { collectionId: collection.id, collectionName: collection.name },
        restoreFocus: true,
        width: '1440px',
        maxWidth: '96vw',
      }),
    );
    const options = vi
      .mocked(TestBed.inject(MatDialog).open)
      .mock.calls.at(-1)?.[1];
    expect(Object.isFrozen(options?.data)).toBe(true);
    http.expectNone(() => true);
    fixture.destroy();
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
    expect(TestBed.inject(ChatHistoryStore).refresh).toHaveBeenCalledOnce();
    TestBed.tick();
    http.expectNone({ method: 'GET' });
    confirm.mockRestore();
    fixture.destroy();
    http.verify();
  });
});

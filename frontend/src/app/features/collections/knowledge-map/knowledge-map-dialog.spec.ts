import { provideHttpClient } from '@angular/common/http';
import {
  HttpTestingController,
  provideHttpClientTesting,
} from '@angular/common/http/testing';
import {
  DeferBlockBehavior,
  DeferBlockState,
  TestBed,
} from '@angular/core/testing';
import { By } from '@angular/platform-browser';
import {
  NgDiagramSelectionService,
  NgDiagramViewportService,
} from 'ng-diagram';
import { MAT_DIALOG_DATA, MatDialogRef } from '@angular/material/dialog';
import { TranslocoTestingModule } from '@jsverse/transloco';
import {
  CollectionGraphVisualization,
  GraphNode,
  provideApi,
} from '../../../api';
import english from '../../../../../public/i18n/en.json';
import { KnowledgeMapDialog } from './knowledge-map-dialog';
import {
  KNOWLEDGE_MAP_LAYOUT,
  KnowledgeMapCanvas,
} from './knowledge-map-canvas';

const node = (id: string, label: string): GraphNode => ({
  id,
  label,
  kind: 'entity',
  description: '',
  class_ids: [
    'https://salvatoredigenua.github.io/agentic-rag-platform/kg/Concept',
  ],
  document_ids: ['doc-a'],
  evidence: [],
});
const graph: CollectionGraphVisualization = {
  collection_id: 'collection-a',
  ontology_id: 'ontology-active',
  ontology_number: 3,
  ontology_version: 'ontology-active',
  documents: [
    {
      id: 'doc-a',
      name: 'Energy.pdf',
      status: 'ready',
      snapshot_available: true,
    },
    {
      id: 'doc-b',
      name: 'Battery.pdf',
      status: 'indexing',
      snapshot_available: true,
    },
  ],
  total_documents: 2,
  documents_truncated: false,
  nodes: [
    node('battery', 'Battery'),
    node('storage', 'Storage'),
    node('isolated', 'Isolated entity'),
  ],
  edges: [
    {
      id: 'relation',
      source: 'battery',
      target: 'storage',
      label: 'supports',
      predicate: 'https://example.org/supports',
      kind: 'relation',
      description: 'Extracted relationship',
      document_ids: ['doc-a'],
      evidence: [
        {
          document_id: 'doc-a',
          document_name: 'Energy.pdf',
          page_number: 4,
          quote: '<script>plain text</script> Stored energy.',
        },
      ],
    },
  ],
  ontology_nodes: [
    { ...node('class-a', 'Device'), kind: 'class', document_ids: [] },
    { ...node('class-b', 'Technology'), kind: 'class', document_ids: [] },
  ],
  ontology_edges: [
    {
      id: 'schema-relation',
      source: 'class-a',
      target: 'class-b',
      predicate: 'https://example.org/subClassOf',
      label: 'Subclass of',
      kind: 'subclass',
      description: 'Approved parent class',
      document_ids: [],
      evidence: [],
    },
  ],
  truncated: false,
  warnings: [],
};

describe('KnowledgeMapDialog', () => {
  const url = '/api/knowledge-graph/collections/collection-a/visualization';
  beforeEach(() =>
    TestBed.configureTestingModule({
      deferBlockBehavior: DeferBlockBehavior.Manual,
      imports: [
        KnowledgeMapDialog,
        TranslocoTestingModule.forRoot({
          langs: { en: english },
          translocoConfig: { defaultLang: 'en', availableLangs: ['en'] },
          preloadLangs: true,
        }),
      ],
      providers: [
        {
          provide: KNOWLEDGE_MAP_LAYOUT,
          useValue: () =>
            Promise.reject(new Error('fixture layout unavailable')),
        },
        provideHttpClient(),
        provideHttpClientTesting(),
        provideApi({ basePath: '/api' }),
        {
          provide: MAT_DIALOG_DATA,
          useValue: {
            collectionId: 'collection-a',
            collectionName: 'Energy collection',
          },
        },
        { provide: MatDialogRef, useValue: { close: vi.fn() } },
      ],
    }),
  );
  beforeEach(() =>
    TestBed.overrideComponent(KnowledgeMapCanvas, {
      set: {
        template: '',
        providers: [
          {
            provide: NgDiagramSelectionService,
            useValue: {
              deselectAll: vi.fn().mockResolvedValue(undefined),
              select: vi.fn().mockResolvedValue(undefined),
            },
          },
          { provide: NgDiagramViewportService, useValue: {} },
        ],
      },
    }),
  );
  function create(chooseDocuments = true) {
    const fixture = TestBed.createComponent(KnowledgeMapDialog);
    if (chooseDocuments) fixture.componentInstance.setView('documents');
    const http = TestBed.inject(HttpTestingController);
    return {
      fixture,
      component: fixture.componentInstance,
      http,
      element: fixture.nativeElement as HTMLElement,
    };
  }

  it('renders a translated accessible name on the actual Material close button', async () => {
    const { fixture, http, element } = create();
    http.expectOne(url).flush(graph);
    await fixture.whenStable();
    const close = element.querySelector<HTMLButtonElement>(
      'button[mat-dialog-close]',
    )!;
    expect(close.getAttribute('aria-label')).toBe(english.knowledgeMap.close);
    close.click();
    expect(TestBed.inject(MatDialogRef).close).toHaveBeenCalled();
    fixture.destroy();
    http.verify();
  });

  it('keeps untrusted and long names intact in equivalent native lists when the canvas is deferred', async () => {
    const { fixture, http, element } = create();
    const label =
      '<script>plain text</script> An isolated entity with a label longer than twenty eight characters';
    http
      .expectOne(url)
      .flush({ ...graph, nodes: [node('long', label)], edges: [] });
    await fixture.whenStable();
    const button = element.querySelector('.accessible-list button')!;
    expect(button.textContent?.trim()).toBe(label);
    expect(element.querySelector('script')).toBeNull();
    expect(element.textContent).toContain(english.knowledgeMap.noRelations);
    expect(element.querySelector('app-knowledge-map-canvas')).toBeNull();
    fixture.destroy();
    http.verify();
  });

  it('starts with approved ontology once and preserves the user view across refreshes', async () => {
    const { fixture, component, http } = create(false);
    http.expectOne(url).flush(graph);
    await fixture.whenStable();
    expect(component.view()).toBe('ontology');
    component.setView('documents');
    component.refresh();
    http.expectOne(url).flush(graph);
    await fixture.whenStable();
    expect(component.view()).toBe('documents');
    fixture.destroy();
    http.verify();
  });

  it('binds native-list selection to the deferred canvas and keeps source evidence usable after layout failure', async () => {
    const { fixture, component, http, element } = create();
    http.expectOne(url).flush(graph);
    await fixture.whenStable();
    const [deferred] = await fixture.getDeferBlocks();
    await deferred.render(DeferBlockState.Complete);
    await fixture.whenStable();
    const canvas = fixture.debugElement.query(By.directive(KnowledgeMapCanvas))
      .componentInstance as KnowledgeMapCanvas;
    expect(canvas.failed()).toBe(true);
    const relation = [
      ...element.querySelectorAll<HTMLButtonElement>('.accessible-list button'),
    ].find((button) => button.textContent?.includes('supports'))!;
    relation.click();
    await fixture.whenStable();
    expect(canvas.selected()).toEqual({ type: 'edge', id: 'relation' });
    expect(element.querySelector('aside')?.textContent).toContain(
      'Physical page 4',
    );
    canvas.selection.emit({ type: 'node', id: 'isolated' });
    await fixture.whenStable();
    expect(component.selection()).toEqual({ type: 'node', id: 'isolated' });
    expect(element.querySelector('aside')?.textContent).toContain(
      'No direct excerpt',
    );
    fixture.destroy();
    http.verify();
  });

  it('starts in document view when there is no approved ontology', async () => {
    const { fixture, component, http } = create(false);
    http.expectOne(url).flush({ ...graph, ontology_id: null });
    await fixture.whenStable();
    expect(component.view()).toBe('documents');
    fixture.destroy();
    http.verify();
  });

  it('loads read-only immutable scope and cancels superseded filters and requests on close', async () => {
    const { fixture, component, http, element } = create();
    const initial = http.expectOne(url);
    expect(initial.request.method).toBe('GET');
    expect(Object.isFrozen(component.data)).toBe(true);
    component.selectDocument('doc-a');
    expect(initial.cancelled).toBe(true);
    const first = http.expectOne(`${url}?document_id=doc-a`);
    component.selectDocument('doc-b');
    expect(first.cancelled).toBe(true);
    const latest = http.expectOne(`${url}?document_id=doc-b`);
    latest.flush({ ...graph, nodes: [node('latest', 'Latest scope')] });
    await fixture.whenStable();
    expect(component.graph().nodes[0].id).toBe('latest');
    expect((element.querySelector('select') as HTMLSelectElement).value).toBe(
      'doc-b',
    );
    component.refresh();
    const refresh = http.expectOne(`${url}?document_id=doc-b`);
    await fixture.whenStable();
    refresh.flush(graph);
    await fixture.whenStable();
    expect((element.querySelector('select') as HTMLSelectElement).value).toBe(
      'doc-b',
    );
    component.refresh();
    const closing = http.expectOne(`${url}?document_id=doc-b`);
    fixture.destroy();
    expect(closing.cancelled).toBe(true);
    http.verify({ ignoreCancelled: true });
  });

  it('shows loading, recoverable errors, empty and partial results', async () => {
    const { fixture, component, http, element } = create();
    await fixture.whenStable();
    expect(element.textContent).toContain('Loading saved knowledge');
    http.expectOne(url).flush({}, { status: 503, statusText: 'Unavailable' });
    await fixture.whenStable();
    expect(element.querySelector('[role="alert"]')?.textContent).toContain(
      'Could not load',
    );
    (
      element.querySelector('[role="alert"] button') as HTMLButtonElement
    ).click();
    http.expectOne(url).flush({
      ...graph,
      nodes: [],
      edges: [],
      truncated: true,
      documents_truncated: true,
      total_documents: 240,
      warnings: ['Some snapshots unavailable'],
    });
    await fixture.whenStable();
    expect(element.textContent).toContain('Partial view');
    const notes = element.querySelector<HTMLDetailsElement>(
      '.map-notices details',
    )!;
    expect(notes.open).toBe(false);
    notes.querySelector('summary')!.click();
    expect(notes.open).toBe(true);
    expect(notes.textContent).toContain('Some snapshots unavailable');
    expect(element.textContent).toContain('No extracted knowledge available');
    expect(component.error()).toBe(false);
    fixture.destroy();
    http.verify();
  });

  it('selects nodes and relationships from keyboard/list and shows only real provenance as text', async () => {
    const { fixture, component, http, element } = create();
    http.expectOne(url).flush(graph);
    await fixture.whenStable();
    const isolated = [
      ...element.querySelectorAll<HTMLButtonElement>('.accessible-list button'),
    ].find((button) => button.textContent?.includes('Isolated'))!;
    isolated.click();
    await fixture.whenStable();
    expect(element.querySelector('aside')?.textContent).toContain(
      'No direct excerpt',
    );
    expect(element.querySelector('aside')?.textContent).toContain('Concept');
    const relation = [
      ...element.querySelectorAll<HTMLButtonElement>('.accessible-list button'),
    ].find((button) => button.textContent?.includes('supports'))!;
    expect(relation.textContent).toContain('Battery — supports → Storage');
    relation.click();
    await fixture.whenStable();
    const inspector = element.querySelector('aside')!;
    expect(inspector.textContent).toContain('Physical page 4');
    expect(inspector.textContent).toContain('<script>plain text</script>');
    expect(inspector.querySelector('script')).toBeNull();
    expect(inspector.textContent?.match(/Energy\.pdf/g)).toHaveLength(1);
    expect(inspector.textContent).not.toContain('https://example.org/supports');
    expect(
      element.querySelector('.sr-only[aria-live="polite"]')?.textContent,
    ).toContain('supports');
    component.setSearch('no such match');
    await fixture.whenStable();
    expect(component.selection()).toBeNull();
    expect(element.textContent).toContain('No matching');
    element.querySelector<HTMLButtonElement>('.map-state button')!.click();
    await fixture.whenStable();
    expect(component.search()).toBe('');
    expect(document.activeElement).toBe(
      element.querySelector('input[type="search"]'),
    );
    component.setSearch('supports');
    await fixture.whenStable();
    expect(component.graph().nodes).toHaveLength(2);
    http.expectNone(() => true);
    fixture.destroy();
    http.verify();
  });

  it('hides the document filter in ontology view and restores its previous value', async () => {
    const { fixture, component, http, element } = create();
    http.expectOne(url).flush(graph);
    component.selectDocument('doc-b');
    http.expectOne(`${url}?document_id=doc-b`).flush(graph);
    component.setSearch('Battery');
    component.select('node', 'battery');
    component.setView('ontology');
    await fixture.whenStable();
    expect(component.search()).toBe('');
    expect(component.selected()).toBeNull();
    expect(component.graph().nodes.map((node) => node.id)).toEqual([
      'class-a',
      'class-b',
    ]);
    expect(element.querySelector('select')).toBeNull();
    expect(element.textContent).toContain('revision 3');
    component.select('edge', 'schema-relation');
    await fixture.whenStable();
    expect(element.querySelector('aside')?.textContent).toContain(
      'Approved parent class',
    );
    expect(element.querySelector('aside')?.textContent).toContain(
      english.knowledgeMap.noOntologyEvidence,
    );
    expect(element.querySelector('aside blockquote')).toBeNull();
    component.setView('documents');
    await fixture.whenStable();
    expect(element.querySelector('select')?.value).toBe('doc-b');
    fixture.destroy();
    http.verify();
  });

  it('prefers verified ontology citations and labels same-predicate document examples separately', async () => {
    const { fixture, component, http, element } = create(false);
    const example = graph.edges[0].evidence[0];
    const direct = {
      ...example,
      page_number: 9,
      quote: 'Quoted by the approved proposal.',
    };
    const edge = {
      ...graph.ontology_edges[0],
      kind: 'schema_relation',
      predicate: graph.edges[0].predicate,
    };
    http.expectOne(url).flush({
      ...graph,
      ontology_edges: [edge, { ...edge, id: 'direct', evidence: [direct] }],
    });
    component.select('edge', edge.id);
    await fixture.whenStable();
    expect(element.querySelector('aside h4')?.textContent).toContain(
      english.knowledgeMap.ontologyExamples,
    );
    expect(element.querySelector('aside blockquote')?.textContent).toContain(
      example.quote,
    );
    component.select('edge', 'direct');
    await fixture.whenStable();
    expect(element.querySelector('aside h4')?.textContent).toContain(
      english.knowledgeMap.ontologySources,
    );
    expect(element.querySelector('aside blockquote')?.textContent).toContain(
      direct.quote,
    );
    fixture.destroy();
    http.verify();
  });
});

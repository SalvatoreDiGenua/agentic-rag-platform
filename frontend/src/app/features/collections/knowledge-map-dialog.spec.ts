import { provideHttpClient } from '@angular/common/http';
import {
  HttpTestingController,
  provideHttpClientTesting,
} from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { MAT_DIALOG_DATA, MatDialogRef } from '@angular/material/dialog';
import { TranslocoTestingModule } from '@jsverse/transloco';
import { CollectionGraphVisualization, GraphNode, provideApi } from '../../api';
import english from '../../../../public/i18n/en.json';
import { KnowledgeMapDialog } from './knowledge-map-dialog';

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
      imports: [
        KnowledgeMapDialog,
        TranslocoTestingModule.forRoot({
          langs: { en: english },
          translocoConfig: { defaultLang: 'en', availableLangs: ['en'] },
          preloadLangs: true,
        }),
      ],
      providers: [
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
  function create() {
    const fixture = TestBed.createComponent(KnowledgeMapDialog);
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

  it('keeps full SVG accessible labels while hiding shortened visual text', async () => {
    const { fixture, http, element } = create();
    const label =
      'An isolated entity with a label longer than twenty eight characters';
    http
      .expectOne(url)
      .flush({ ...graph, nodes: [node('long', label)], edges: [] });
    await fixture.whenStable();
    const mark = element.querySelector('.graph-node')!;
    expect(mark.getAttribute('aria-label')).toContain(label);
    expect(mark.getAttribute('aria-label')).toContain(`${label.slice(0, 27)}…`);
    expect(mark.querySelector('title')?.textContent).toBe(label);
    expect(mark.querySelector('text')?.textContent?.trim()).toBe(
      `${label.slice(0, 27)}…`,
    );
    expect(mark.querySelector('text')?.getAttribute('aria-hidden')).toBe(
      'true',
    );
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
    expect(element.textContent).toContain('Some snapshots unavailable');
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
    const mark = element.querySelector('.graph-edge')!;
    expect(mark.querySelector('text')?.getAttribute('aria-hidden')).toBe(
      'true',
    );
    expect(mark.getAttribute('aria-label')).toContain('supports');
    mark.dispatchEvent(
      new KeyboardEvent('keydown', { key: 'Enter', bubbles: true }),
    );
    await fixture.whenStable();
    const inspector = element.querySelector('aside')!;
    expect(inspector.textContent).toContain('Physical page 4');
    expect(inspector.textContent).toContain('<script>plain text</script>');
    expect(inspector.querySelector('script')).toBeNull();
    expect(
      element.querySelector('.sr-only[aria-live="polite"]')?.textContent,
    ).toContain('supports');
    component.setSearch('no such match');
    await fixture.whenStable();
    expect(component.selection()).toBeNull();
    expect(element.textContent).toContain('No matching');
    component.setSearch('supports');
    await fixture.whenStable();
    expect(component.graph().nodes).toHaveLength(2);
    http.expectNone(() => true);
    fixture.destroy();
    http.verify();
  });

  it('separates active approved declarations from assertions and preserves disabled document scope', async () => {
    const { fixture, component, http, element } = create();
    http.expectOne(url).flush(graph);
    component.setSearch('Battery');
    component.select('node', 'battery');
    component.zoomBy(0.2);
    component.setView('ontology');
    await fixture.whenStable();
    expect(component.search()).toBe('');
    expect(component.selected()).toBeNull();
    expect(component.graph().nodes.map((node) => node.id)).toEqual([
      'class-a',
      'class-b',
    ]);
    expect(
      (element.querySelector('select') as HTMLSelectElement).disabled,
    ).toBe(true);
    expect(element.textContent).toContain('revision 3');
    component.select('edge', 'schema-relation');
    await fixture.whenStable();
    expect(element.querySelector('aside')?.textContent).toContain(
      'Approved parent class',
    );
    expect(element.querySelector('aside')?.textContent).toContain(
      'Approved schema declaration',
    );
    expect(element.querySelector('aside blockquote')).toBeNull();
    component.setView('documents');
    for (let i = 0; i < 30; i++) component.zoomBy(0.2);
    expect(component.zoom()).toBe(2);
    for (let i = 0; i < 30; i++) component.zoomBy(-0.2);
    expect(component.zoom()).toBe(0.1);
    component.fit();
    expect(component.zoom()).toBe(component.fitScale());
    expect(component.zoom()).toBeLessThanOrEqual(1);
    fixture.destroy();
    http.verify();
  });
});

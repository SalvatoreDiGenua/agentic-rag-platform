import { ComponentFixture, TestBed } from '@angular/core/testing';
import {
  NgDiagramSelectionService,
  NgDiagramViewportService,
} from 'ng-diagram';
import { TranslocoTestingModule } from '@jsverse/transloco';
import english from '../../../../../public/i18n/en.json';
import {
  KNOWLEDGE_MAP_LAYOUT,
  KnowledgeMapCanvas,
} from './knowledge-map-canvas';
import { KnowledgeMapLayout } from './knowledge-map-layout';

describe('KnowledgeMapCanvas lifecycle', () => {
  let fixture: ComponentFixture<KnowledgeMapCanvas>;
  const selection = {
    deselectAll: vi.fn().mockResolvedValue(undefined),
    select: vi.fn().mockResolvedValue(undefined),
  };
  const viewport = {
    setViewport: vi.fn().mockResolvedValue(undefined),
    moveViewportBy: vi.fn().mockResolvedValue(undefined),
  };
  const pending: {
    resolve: (layout: KnowledgeMapLayout) => void;
    reject: (error: Error) => void;
  }[] = [];
  const layout = (id: string): KnowledgeMapLayout => ({
    nodes: [
      {
        id,
        type: 'knowledge-node',
        position: { x: 0, y: 0 },
        size: { width: 224, height: 88 },
        data: {
          record: {
            id,
            label: id,
            description: '',
            kind: 'entity',
            class_ids: [],
            document_ids: [],
            evidence: [],
          },
        },
      },
    ],
    edges: [],
    bounds: { x: -100, y: -40, width: 400, height: 200 },
  });

  beforeEach(() => {
    pending.length = 0;
    vi.clearAllMocks();
    TestBed.configureTestingModule({
      imports: [
        KnowledgeMapCanvas,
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
            new Promise<KnowledgeMapLayout>((resolve, reject) =>
              pending.push({ resolve, reject }),
            ),
        },
      ],
    });
    TestBed.overrideComponent(KnowledgeMapCanvas, {
      set: {
        template: '<div #viewport></div>',
        providers: [
          { provide: NgDiagramSelectionService, useValue: selection },
          { provide: NgDiagramViewportService, useValue: viewport },
        ],
      },
    });
    fixture = TestBed.createComponent(KnowledgeMapCanvas);
    fixture.componentRef.setInput('nodes', []);
    fixture.componentRef.setInput('edges', []);
    fixture.componentRef.setInput('view', 'documents');
    fixture.detectChanges();
  });

  afterEach(() => vi.unstubAllGlobals());

  it('publishes only the latest layout when requests resolve in reverse order', async () => {
    fixture.componentRef.setInput('nodes', [
      layout('new').nodes[0].data!.record,
    ]);
    fixture.detectChanges();
    pending[1].resolve(layout('new'));
    await fixture.whenStable();
    expect(fixture.componentInstance.frame()?.model.getNodes()[0].id).toBe(
      'new',
    );
    pending[0].resolve(layout('old'));
    await fixture.whenStable();
    expect(fixture.componentInstance.frame()?.model.getNodes()[0].id).toBe(
      'new',
    );
  });

  it('exposes recoverable failure, retries, and ignores completion after destruction', async () => {
    pending[0].reject(new Error('layout unavailable'));
    await fixture.whenStable();
    expect(fixture.componentInstance.failed()).toBe(true);
    expect(fixture.componentInstance.loading()).toBe(false);
    fixture.componentInstance.retry();
    fixture.detectChanges();
    expect(fixture.componentInstance.loading()).toBe(true);
    fixture.destroy();
    pending[1].resolve(layout('closed'));
    await Promise.resolve();
    expect(fixture.componentInstance.frame()).toBeNull();
  });

  it('restores list selection after measurement without echo and fits shifted label bounds', async () => {
    const component = fixture.componentInstance;
    const emitted = vi.fn();
    component.selection.subscribe(emitted);
    fixture.componentRef.setInput('selected', { type: 'node', id: 'chosen' });
    pending[0].resolve(layout('chosen'));
    await fixture.whenStable();
    const host = fixture.nativeElement.querySelector('div') as HTMLElement;
    Object.defineProperties(host, {
      clientWidth: { value: 800 },
      clientHeight: { value: 520 },
    });
    selection.deselectAll.mockImplementationOnce(async () => {
      component.selectionChanged({
        selectedNodes: [],
        selectedEdges: [],
        previousNodes: [],
        previousEdges: [],
      });
    });
    await component.diagramReady(component.frame()!.generation);
    expect(selection.select).toHaveBeenLastCalledWith(['chosen'], []);
    expect(viewport.setViewport).toHaveBeenLastCalledWith(216, 149.6, 1.84);
    expect(emitted).not.toHaveBeenCalled();
    const destroy = vi.spyOn(component.frame()!.model, 'destroy');
    fixture.destroy();
    expect(destroy).toHaveBeenCalledOnce();
  });

  it('removes a stale graph while the next layout loads and destroys its adapter after unregistering', async () => {
    const component = fixture.componentInstance;
    pending[0].resolve(layout('first'));
    await fixture.whenStable();
    const old = component.frame()!.model;
    const destroy = vi.spyOn(old, 'destroy');
    fixture.componentRef.setInput('nodes', [
      layout('next').nodes[0].data!.record,
    ]);
    fixture.detectChanges();
    expect(component.frame()).toBeNull();
    await fixture.whenStable();
    expect(destroy).toHaveBeenCalledOnce();
    pending[1].resolve(layout('next'));
    await fixture.whenStable();
    expect(component.frame()!.model.getNodes()[0].id).toBe('next');
  });

  it('recovers from a selection-service rejection without poisoning later selection requests', async () => {
    const component = fixture.componentInstance;
    fixture.componentRef.setInput('selected', { type: 'node', id: 'chosen' });
    pending[0].resolve(layout('chosen'));
    await fixture.whenStable();
    selection.select.mockRejectedValueOnce(new Error('replaced model'));
    await component.diagramReady(component.frame()!.generation);
    expect(component.failed()).toBe(true);
    component.retry();
    fixture.detectChanges();
    pending[1].resolve(layout('chosen'));
    await fixture.whenStable();
    await component.diagramReady(component.frame()!.generation);
    expect(selection.select).toHaveBeenLastCalledWith(['chosen'], []);
    expect(component.failed()).toBe(false);
    expect(component.loading()).toBe(false);
  });

  it('seeds the measured viewport before renderer initialization and still fits after readiness', async () => {
    const component = fixture.componentInstance;
    const host = fixture.nativeElement.querySelector('div') as HTMLElement;
    Object.defineProperties(host, {
      clientWidth: { value: 800 },
      clientHeight: { value: 520 },
    });
    pending[0].resolve(layout('preview'));
    await fixture.whenStable();
    expect(component.frame()!.model.getMetadata().viewport).toEqual({
      x: 216,
      y: 149.6,
      scale: 1.84,
    });
    expect(viewport.setViewport).not.toHaveBeenCalled();
    await component.diagramReady(component.frame()!.generation);
    expect(viewport.setViewport).toHaveBeenLastCalledWith(216, 149.6, 1.84);
  });

  it('fits a tall bounded graph on mobile, refits only on resize, and disconnects its observer', async () => {
    const observe = vi.fn(),
      disconnect = vi.fn();
    let resized = () => undefined;
    vi.stubGlobal(
      'ResizeObserver',
      class {
        observe = observe;
        disconnect = disconnect;
        constructor(callback: () => undefined) {
          resized = callback;
        }
      },
    );
    const component = fixture.componentInstance;
    const host = fixture.nativeElement.querySelector('div') as HTMLElement;
    let width = 390;
    Object.defineProperties(host, {
      clientWidth: { get: () => width },
      clientHeight: { value: 380 },
    });
    const tall = {
      ...layout('chain'),
      bounds: { x: -100, y: -40, width: 400, height: 60000 },
    };
    pending[0].resolve(tall);
    await fixture.whenStable();
    fixture.detectChanges();
    await component.diagramReady(component.frame()!.generation);
    const [x, y, scale] = viewport.setViewport.mock.lastCall!;
    expect(scale).toBeLessThan(0.01);
    expect(x + tall.bounds.x * scale).toBeGreaterThanOrEqual(32);
    expect(y + tall.bounds.y * scale).toBeCloseTo(32);
    expect(y + (tall.bounds.y + tall.bounds.height) * scale).toBeCloseTo(348);
    viewport.setViewport.mockClear();
    component.viewportChanged({
      viewport: { x: 20, y: 10, scale: 1 },
      previousViewport: { x, y, scale },
    });
    expect(viewport.setViewport).not.toHaveBeenCalled();
    width = 768;
    expect(observe).toHaveBeenCalledWith(host);
    resized();
    await Promise.resolve();
    expect(viewport.setViewport).toHaveBeenCalledOnce();
    expect(observe).toHaveBeenCalledWith(host);
    fixture.destroy();
    expect(disconnect).toHaveBeenCalledOnce();
  });

  it('uses the newly selected edge in plural events and clears on an empty selection', () => {
    const component = fixture.componentInstance;
    const emitted = vi.fn();
    component.selection.subscribe(emitted);
    const old = { id: 'old', source: 'a', target: 'b', data: {} };
    const latest = { id: 'edge-new', source: 'a', target: 'b', data: {} };
    component.selectionChanged({
      selectedNodes: [],
      selectedEdges: [old, latest],
      previousNodes: [],
      previousEdges: [old],
    });
    expect(emitted).toHaveBeenLastCalledWith({ type: 'edge', id: 'edge-new' });
    fixture.componentRef.setInput('selected', { type: 'edge', id: 'edge-new' });
    component.selectionChanged({
      selectedNodes: [],
      selectedEdges: [],
      previousNodes: [],
      previousEdges: [],
    });
    expect(emitted).toHaveBeenLastCalledWith(null);
    expect(component.config.nodeDraggingEnabled).toBe(false);
    expect(component.config.shortcuts).toEqual([]);
    expect(component.config.linking?.defaultRelinkable).toBe(false);
    expect(component.config.resize?.defaultResizable).toBe(false);
    expect(component.config.nodeRotation?.defaultRotatable).toBe(false);
    expect(component.config.danglingEdges?.enabled).toBe(false);
  });
});

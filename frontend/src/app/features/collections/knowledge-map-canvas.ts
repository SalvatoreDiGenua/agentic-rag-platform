import {
  afterRenderEffect,
  Component,
  computed,
  DestroyRef,
  effect,
  ElementRef,
  forwardRef,
  inject,
  InjectionToken,
  Injector,
  input,
  output,
  signal,
  untracked,
  viewChild,
} from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatIconModule } from '@angular/material/icon';
import { TranslocoPipe } from '@jsverse/transloco';
import {
  initializeModel,
  ModelAdapter,
  NgDiagramComponent,
  NgDiagramConfig,
  NgDiagramEdgeTemplateMap,
  NgDiagramMinimapComponent,
  NgDiagramNodeTemplateMap,
  NgDiagramSelectionService,
  NgDiagramViewportService,
  provideNgDiagram,
  Rect,
  SelectionChangedEvent,
  ViewportChangedEvent,
} from 'ng-diagram';
import { GraphEdge, GraphNode } from '../../api';
import {
  KnowledgeMapLayout,
  KnowledgeMapSelection,
  layoutKnowledgeMap,
} from './knowledge-map-layout';
import {
  KNOWLEDGE_MAP_NODE_NAME,
  KNOWLEDGE_MAP_SELECT,
  KnowledgeMapNode,
  KNOWLEDGE_MAP_SCALE,
  NODE_SELECTION_ZOOM,
  EDGE_SELECTION_ZOOM,
} from './knowledge-map-node';
import { KnowledgeMapEdge } from './knowledge-map-edge';

interface DiagramFrame {
  generation: number;
  model: ModelAdapter;
  bounds: Rect;
}

export const KNOWLEDGE_MAP_LAYOUT = new InjectionToken<
  typeof layoutKnowledgeMap
>('knowledge map layout', { factory: () => layoutKnowledgeMap });

@Component({
  selector: 'app-knowledge-map-canvas',
  imports: [
    NgDiagramComponent,
    NgDiagramMinimapComponent,
    MatButtonModule,
    MatIconModule,
    TranslocoPipe,
  ],
  providers: [
    provideNgDiagram(),
    {
      provide: KNOWLEDGE_MAP_SCALE,
      useFactory: (canvas: KnowledgeMapCanvas) => canvas.scale,
      deps: [forwardRef(() => KnowledgeMapCanvas)],
    },
    {
      provide: KNOWLEDGE_MAP_SELECT,
      useFactory:
        (canvas: KnowledgeMapCanvas) => (selection: KnowledgeMapSelection) =>
          canvas.choose(selection),
      deps: [forwardRef(() => KnowledgeMapCanvas)],
    },
    {
      provide: KNOWLEDGE_MAP_NODE_NAME,
      useFactory: (canvas: KnowledgeMapCanvas) => (id: string) =>
        canvas.nodes().find((node) => node.id === id)?.label ?? id,
      deps: [forwardRef(() => KnowledgeMapCanvas)],
    },
  ],
  templateUrl: './knowledge-map-canvas.html',
  styleUrl: './knowledge-map-canvas.scss',
})
export class KnowledgeMapCanvas {
  readonly nodes = input.required<GraphNode[]>();
  readonly edges = input.required<GraphEdge[]>();
  readonly view = input.required<'documents' | 'ontology'>();
  readonly selected = input<KnowledgeMapSelection>(null);
  readonly selection = output<KnowledgeMapSelection>();
  readonly loading = signal(true);
  readonly failed = signal(false);
  readonly frame = signal<DiagramFrame | null>(null);
  readonly frames = computed(() => (this.frame() ? [this.frame()!] : []));
  readonly ready = signal<number | null>(null);
  readonly minimap = signal(false);
  readonly scale = signal(1);
  readonly nodeInteractive = computed(
    () => this.scale() >= NODE_SELECTION_ZOOM,
  );
  readonly edgeInteractive = computed(
    () => this.scale() >= EDGE_SELECTION_ZOOM,
  );
  readonly overview = computed(
    () =>
      !this.nodeInteractive() ||
      (this.edges().length > 0 && !this.edgeInteractive()),
  );
  readonly zoomPercent = computed(() => Math.round(this.scale() * 100));
  readonly viewportElement = viewChild<ElementRef<HTMLElement>>('viewport');
  readonly nodeTemplates = new NgDiagramNodeTemplateMap([
    ['knowledge-node', KnowledgeMapNode],
  ]);
  readonly edgeTemplates = new NgDiagramEdgeTemplateMap([
    ['knowledge-edge', KnowledgeMapEdge],
  ]);
  readonly config: NgDiagramConfig = {
    nodeDraggingEnabled: false,
    resize: { defaultResizable: false },
    nodeRotation: { defaultRotatable: false },
    linking: { defaultRelinkable: false, validateConnection: () => false },
    danglingEdges: { enabled: false },
    shortcuts: [],
    viewportPanningEnabled: true,
    zoom: { min: 0.001, max: 2 },
  };
  private readonly injector = inject(Injector);
  private readonly layout = inject(KNOWLEDGE_MAP_LAYOUT);
  private readonly selectionService = inject(NgDiagramSelectionService);
  private readonly viewportService = inject(NgDiagramViewportService);
  private readonly revision = signal(0);
  private generation = 0;
  private disposed = false;
  private retired: ModelAdapter[] = [];
  private applyingSelection = false;
  private selectionRevision = 0;
  private selectionQueue = Promise.resolve();
  private currentViewport = { x: 0, y: 0, scale: 1 };

  constructor() {
    effect(() => {
      const nodes = this.nodes(),
        edges = this.edges(),
        view = this.view();
      this.revision();
      untracked(() => {
        void this.load(nodes, edges, view);
      });
    });
    effect(() => {
      const selected = this.selected(),
        generation = this.ready();
      if (generation !== null)
        untracked(() => {
          void this.applySelection(selected, generation);
        });
    });
    afterRenderEffect((cleanup) => {
      this.frame();
      for (const model of this.retired.splice(0)) model.destroy();
      const element = this.viewportElement()?.nativeElement;
      if (!element || typeof ResizeObserver === 'undefined') return;
      const observer = new ResizeObserver(() => {
        if (this.ready() !== null) void this.fit();
      });
      observer.observe(element);
      cleanup(() => observer.disconnect());
    });
    inject(DestroyRef).onDestroy(() => {
      this.disposed = true;
      this.generation++;
      for (const model of this.retired.splice(0)) model.destroy();
      this.frame()?.model.destroy();
    });
  }

  private async load(
    nodes: GraphNode[],
    edges: GraphEdge[],
    view: 'documents' | 'ontology',
  ): Promise<void> {
    const generation = ++this.generation;
    this.ready.set(null);
    this.loading.set(true);
    this.failed.set(false);
    const previous = this.frame();
    if (previous) {
      this.retired.push(previous.model);
      this.frame.set(null);
    }
    try {
      const layout: KnowledgeMapLayout = await this.layout(nodes, edges, view);
      if (!this.isCurrent(generation)) return;
      const viewport = this.fittedViewport(layout.bounds);
      const model = initializeModel(
        {
          nodes: layout.nodes,
          edges: layout.edges,
          ...(viewport ? { metadata: { viewport } } : {}),
        },
        this.injector,
      );
      this.frame.set({ generation, model, bounds: layout.bounds });
    } catch {
      if (!this.isCurrent(generation)) return;
      this.loading.set(false);
      this.failed.set(true);
    }
  }

  async diagramReady(generation: number): Promise<void> {
    if (!this.isCurrent(generation)) return;
    this.ready.set(generation);
    await this.applySelection(this.selected(), generation);
    if (!this.isCurrent(generation)) return;
    await this.fit();
    if (!this.isCurrent(generation)) return;
    this.loading.set(false);
  }

  retry(): void {
    this.revision.update((revision) => revision + 1);
  }

  choose(selection: KnowledgeMapSelection): void {
    this.selection.emit(selection);
    const generation = this.ready();
    if (generation !== null) void this.applySelection(selection, generation);
  }

  selectionChanged(event: SelectionChangedEvent): void {
    if (this.applyingSelection) return;
    const previousEdges = new Set(event.previousEdges.map((edge) => edge.id));
    const previousNodes = new Set(event.previousNodes.map((node) => node.id));
    const edge = event.selectedEdges
      .filter((item) => !previousEdges.has(item.id))
      .at(-1);
    const node = event.selectedNodes
      .filter((item) => !previousNodes.has(item.id))
      .at(-1);
    const chosenEdge = edge ?? (!node ? event.selectedEdges.at(-1) : undefined);
    const chosenNode = node ?? event.selectedNodes.at(-1);
    const selection: KnowledgeMapSelection = chosenEdge
      ? { type: 'edge', id: chosenEdge.id }
      : chosenNode
        ? { type: 'node', id: chosenNode.id }
        : null;
    if (
      selection?.id === this.selected()?.id &&
      selection?.type === this.selected()?.type
    )
      return;
    this.choose(selection);
  }

  private applySelection(
    selection: KnowledgeMapSelection,
    generation: number,
  ): Promise<void> {
    const revision = ++this.selectionRevision;
    this.selectionQueue = this.selectionQueue
      .then(async () => {
        if (!this.isCurrent(generation) || revision !== this.selectionRevision)
          return;
        this.applyingSelection = true;
        try {
          await this.selectionService.deselectAll();
          if (
            !this.isCurrent(generation) ||
            revision !== this.selectionRevision
          )
            return;
          if (selection)
            await this.selectionService.select(
              selection.type === 'node' ? [selection.id] : [],
              selection.type === 'edge' ? [selection.id] : [],
            );
        } finally {
          this.applyingSelection = false;
        }
      })
      .catch(() => {
        if (this.isCurrent(generation) && revision === this.selectionRevision) {
          this.ready.set(null);
          this.failed.set(true);
          this.loading.set(false);
        }
      });
    return this.selectionQueue;
  }

  async fit(): Promise<void> {
    const frame = this.frame();
    if (
      !frame ||
      this.ready() !== frame.generation ||
      !this.isCurrent(frame.generation)
    )
      return;
    const viewport = this.fittedViewport(frame.bounds);
    if (!viewport) return;
    const { x, y, scale } = viewport;
    await this.viewportService.setViewport(x, y, scale);
    if (this.isCurrent(frame.generation)) {
      this.currentViewport = viewport;
      this.scale.set(scale);
    }
  }

  private fittedViewport(
    bounds: Rect,
  ): { x: number; y: number; scale: number } | null {
    const element = this.viewportElement()?.nativeElement;
    if (!element) return null;
    const width = element.clientWidth,
      height = element.clientHeight;
    if (width <= 64 || height <= 64) return null;
    const scale = Math.max(
      0.001,
      Math.min(
        2,
        (width - 64) / Math.max(1, bounds.width),
        (height - 64) / Math.max(1, bounds.height),
      ),
    );
    const x = width / 2 - (bounds.x + bounds.width / 2) * scale;
    const y = height / 2 - (bounds.y + bounds.height / 2) * scale;
    return { x, y, scale };
  }

  async zoomBy(factor: number): Promise<void> {
    const element = this.viewportElement()?.nativeElement;
    if (!element || this.ready() === null) return;
    const old = this.currentViewport;
    const scale = Math.max(0.001, Math.min(2, old.scale * factor));
    const ratio = scale / old.scale;
    await this.viewportService.setViewport(
      element.clientWidth / 2 - (element.clientWidth / 2 - old.x) * ratio,
      element.clientHeight / 2 - (element.clientHeight / 2 - old.y) * ratio,
      scale,
    );
  }
  pan(x: number, y: number): void {
    if (this.ready() !== null) void this.viewportService.moveViewportBy(x, y);
  }
  viewportChanged(event: ViewportChangedEvent): void {
    this.currentViewport = event.viewport;
    this.scale.set(event.viewport.scale);
  }
  private isCurrent(generation: number): boolean {
    return !this.disposed && generation === this.generation;
  }
}

import {
  afterRenderEffect,
  Component,
  computed,
  effect,
  ElementRef,
  inject,
  signal,
  viewChild,
} from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { MAT_DIALOG_DATA, MatDialogModule } from '@angular/material/dialog';
import { MatButtonModule } from '@angular/material/button';
import { MatIconModule } from '@angular/material/icon';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { TranslocoPipe } from '@jsverse/transloco';
import { BehaviorSubject, catchError, map, of, switchMap } from 'rxjs';
import {
  CollectionGraphVisualization,
  GraphEdge,
  KnowledgeGraphService,
} from '../../api';
import { filterGraph, layoutGraph } from './graph-layout';

export interface KnowledgeMapDialogData {
  collectionId: string;
  collectionName: string;
}

@Component({
  imports: [
    MatDialogModule,
    MatButtonModule,
    MatIconModule,
    MatFormFieldModule,
    MatInputModule,
    MatProgressBarModule,
    TranslocoPipe,
  ],
  selector: 'app-knowledge-map-dialog',
  styleUrl: './knowledge-map-dialog.scss',
  templateUrl: './knowledge-map-dialog.html',
})
export class KnowledgeMapDialog {
  readonly data = Object.freeze({
    ...inject<KnowledgeMapDialogData>(MAT_DIALOG_DATA),
  });
  private readonly api = inject(KnowledgeGraphService);
  private readonly requests = new BehaviorSubject<string | undefined>(
    undefined,
  );
  readonly model = signal<CollectionGraphVisualization | null>(null);
  readonly loading = signal(true);
  readonly error = signal(false);
  readonly documentId = signal('');
  readonly view = signal<'documents' | 'ontology'>('documents');
  readonly search = signal('');
  readonly selection = signal<{ type: 'node' | 'edge'; id: string } | null>(
    null,
  );
  readonly viewport = viewChild<ElementRef<HTMLElement>>('viewport');
  private readonly viewportSize = signal({ width: 800, height: 440 });
  private readonly zoomOverride = signal<number | null>(null);
  readonly graph = computed(() => {
    const model = this.model();
    return filterGraph(
      this.view() === 'documents'
        ? (model?.nodes ?? [])
        : (model?.ontology_nodes ?? []),
      this.view() === 'documents'
        ? (model?.edges ?? [])
        : (model?.ontology_edges ?? []),
      this.search(),
    );
  });
  readonly layout = computed(() =>
    layoutGraph(this.graph().nodes, this.graph().edges),
  );
  readonly fitScale = computed(() =>
    Math.max(
      0.1,
      Math.min(
        1,
        (this.viewportSize().width - 24) / this.layout().width,
        (this.viewportSize().height - 24) / this.layout().height,
      ),
    ),
  );
  readonly zoom = computed(() => this.zoomOverride() ?? this.fitScale());
  readonly zoomPercent = computed(() => Math.round(this.zoom() * 100));
  readonly selected = computed(() => {
    const selection = this.selection();
    if (!selection) return null;
    const item = (
      selection.type === 'node' ? this.graph().nodes : this.graph().edges
    ).find((item) => item.id === selection.id);
    return item ? { type: selection.type, item } : null;
  });
  readonly selectedClasses = computed(() => {
    const selected = this.selected();
    return selected && 'class_ids' in selected.item
      ? selected.item.class_ids.map(
          (id) =>
            this.model()?.ontology_nodes.find((node) => node.id === id)
              ?.label ?? this.genericClassName(id),
        )
      : [];
  });

  constructor() {
    this.requests
      .pipe(
        switchMap((documentId) => {
          this.loading.set(true);
          this.error.set(false);
          this.model.set(null);
          this.selection.set(null);
          this.fit();
          return this.api
            .getCollectionGraphVisualization(this.data.collectionId, documentId)
            .pipe(
              map((value) => ({ value, failed: false })),
              catchError(() => of({ value: null, failed: true })),
            );
        }),
        takeUntilDestroyed(),
      )
      .subscribe(({ value, failed }) => {
        this.model.set(value);
        this.error.set(failed);
        this.loading.set(false);
      });
    effect(() => {
      if (this.selection() && !this.selected()) this.selection.set(null);
    });
    afterRenderEffect((cleanup) => {
      const element = this.viewport()?.nativeElement;
      if (!element || typeof ResizeObserver === 'undefined') return;
      const observer = new ResizeObserver(() =>
        this.viewportSize.set({
          width: element.clientWidth,
          height: element.clientHeight,
        }),
      );
      observer.observe(element);
      cleanup(() => observer.disconnect());
    });
  }
  selectDocument(id: string): void {
    this.documentId.set(id);
    this.requests.next(id || undefined);
  }
  refresh(): void {
    this.requests.next(this.documentId() || undefined);
  }
  setView(view: 'documents' | 'ontology'): void {
    this.view.set(view);
    this.search.set('');
    this.selection.set(null);
    this.fit();
  }
  setSearch(query: string): void {
    this.search.set(query);
    this.fit();
  }
  select(type: 'node' | 'edge', id: string): void {
    this.selection.set({ type, id });
  }
  zoomBy(delta: number): void {
    this.zoomOverride.set(
      Math.round(Math.max(0.1, Math.min(2, this.zoom() + delta)) * 1000) / 1000,
    );
  }
  fit(): void {
    this.zoomOverride.set(null);
    this.viewport()?.nativeElement.scrollTo?.({ top: 0, left: 0 });
  }
  documentName(id: string): string {
    return (
      this.model()?.documents.find((document) => document.id === id)?.name ?? id
    );
  }
  private genericClassName(id: string): string {
    const namespace =
      'https://salvatoredigenua.github.io/agentic-rag-platform/kg/';
    return id === `${namespace}Entity`
      ? 'Entity'
      : id === `${namespace}Concept`
        ? 'Concept'
        : id;
  }
  nodeName(id: string): string {
    return this.graph().nodes.find((node) => node.id === id)?.label ?? id;
  }
  relationName(edge: GraphEdge): string {
    return `${this.nodeName(edge.source)} — ${edge.label} → ${this.nodeName(edge.target)}`;
  }
}

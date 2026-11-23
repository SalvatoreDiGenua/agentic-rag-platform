import { Component, computed, effect, inject, signal } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { MAT_DIALOG_DATA, MatDialogModule } from '@angular/material/dialog';
import { MatButtonModule } from '@angular/material/button';
import { MatIconModule } from '@angular/material/icon';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { MatTooltipModule } from '@angular/material/tooltip';
import { TranslocoPipe } from '@jsverse/transloco';
import { BehaviorSubject, catchError, map, of, switchMap } from 'rxjs';
import {
  CollectionGraphVisualization,
  GraphEdge,
  KnowledgeGraphService,
} from '../../api';
import { filterGraph } from './graph-layout';
import { KnowledgeMapCanvas } from './knowledge-map-canvas';
import type { KnowledgeMapSelection } from './knowledge-map-layout';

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
    MatTooltipModule,
    TranslocoPipe,
    KnowledgeMapCanvas,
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
  private initialViewChosen = false;
  readonly selection = signal<KnowledgeMapSelection>(null);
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
  readonly otherSourceNames = computed(() => {
    const item = this.selected()?.item;
    if (!item) return [];
    const cited = new Set(
      item.evidence.map((evidence) => evidence.document_id),
    );
    const sources = new Set(item.document_ids);
    return (this.model()?.documents ?? [])
      .filter(({ id }) => sources.has(id) && !cited.has(id))
      .map(({ name }) => name);
  });
  readonly selectedSources = computed(() => {
    const item = this.selected()?.item;
    const quotes = item?.evidence ?? [];
    if (this.view() === 'documents')
      return { label: 'knowledgeMap.sources', quotes };
    if (
      quotes.length ||
      item?.kind !== 'schema_relation' ||
      !('predicate' in item)
    ) {
      return { label: 'knowledgeMap.ontologySources', quotes };
    }
    const examples = new Map<string, (typeof quotes)[number]>();
    for (const edge of this.model()?.edges ?? []) {
      if (edge.predicate !== item.predicate) continue;
      for (const source of edge.evidence) {
        const key = JSON.stringify([
          source.document_id,
          source.page_number,
          source.quote,
        ]);
        examples.set(key, source);
      }
    }
    return {
      label: 'knowledgeMap.ontologyExamples',
      quotes: [...examples.values()].slice(0, 3),
    };
  });

  constructor() {
    this.requests
      .pipe(
        switchMap((documentId) => {
          this.loading.set(true);
          this.error.set(false);
          this.model.set(null);
          this.selection.set(null);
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
        if (value && !this.initialViewChosen) {
          this.view.set(value.ontology_id ? 'ontology' : 'documents');
          this.initialViewChosen = true;
        }
        this.model.set(value);
        this.error.set(failed);
        this.loading.set(false);
      });
    effect(() => {
      if (this.selection() && !this.selected()) this.selection.set(null);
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
    this.initialViewChosen = true;
    this.view.set(view);
    this.search.set('');
    this.selection.set(null);
  }
  setSearch(query: string): void {
    this.search.set(query);
  }
  select(type: 'node' | 'edge', id: string): void {
    this.selection.set({ type, id });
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

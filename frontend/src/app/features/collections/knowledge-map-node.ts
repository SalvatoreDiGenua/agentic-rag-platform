import {
  Component,
  computed,
  inject,
  InjectionToken,
  input,
  Signal,
} from '@angular/core';
import { TranslocoPipe } from '@jsverse/transloco';
import { NgDiagramNodeTemplate, SimpleNode } from 'ng-diagram';
import {
  KnowledgeMapNodeData,
  KnowledgeMapSelection,
} from './knowledge-map-layout';

export const KNOWLEDGE_MAP_SELECT = new InjectionToken<
  (selection: KnowledgeMapSelection) => void
>('knowledge map selection');
export const KNOWLEDGE_MAP_NODE_NAME = new InjectionToken<
  (id: string) => string
>('knowledge map node name');
export const KNOWLEDGE_MAP_SCALE = new InjectionToken<Signal<number>>(
  'knowledge map scale',
);
export const NODE_SELECTION_ZOOM = 24 / 88;
export const EDGE_SELECTION_ZOOM = 24 / 28;

@Component({
  selector: 'app-knowledge-map-node',
  imports: [TranslocoPipe],
  template: `
    <button
      type="button"
      class="node"
      [disabled]="scale() < minimumZoom"
      [class.concept]="node().data?.record?.kind === 'concept'"
      [class.schema]="isSchema()"
      [class.selected]="node().selected"
      [attr.aria-pressed]="!!node().selected"
      [title]="node().data?.record?.label"
      (click)="
        $event.stopPropagation(); choose({ type: 'node', id: node().id })
      "
    >
      <span class="type">{{ typeKey() | transloco }}</span>
      <span class="label">{{ node().data?.record?.label }}</span>
    </button>
  `,
  styles: `
    :host {
      display: block;
      width: 224px;
      height: 88px;
    }
    .node {
      width: 100%;
      height: 100%;
      padding: 10px 14px;
      display: flex;
      flex-direction: column;
      gap: 5px;
      text-align: left;
      border: 1px solid var(--sys-primary);
      border-radius: 8px;
      color: var(--sys-on-surface);
      background: var(--sys-surface);
      font: inherit;
      cursor: pointer;
    }
    .concept {
      border-style: dashed;
      border-color: var(--sys-accent-dark);
    }
    .schema {
      border-color: var(--sys-on-surface-muted);
      background: var(--sys-surface-muted);
    }
    .type {
      color: var(--sys-on-surface-muted);
      font-size: 11px;
      line-height: 16px;
    }
    .label {
      display: -webkit-box;
      -webkit-line-clamp: 2;
      -webkit-box-orient: vertical;
      overflow: hidden;
      overflow-wrap: anywhere;
      font-size: 14px;
      line-height: 20px;
      font-weight: 600;
    }
    .node:hover {
      background: var(--sys-surface-muted);
    }
    .node.selected {
      border-width: 2px;
      border-color: var(--sys-primary-dark);
    }
    .node:focus-visible {
      outline: 3px solid var(--sys-primary);
      outline-offset: 3px;
    }
  `,
})
export class KnowledgeMapNode implements NgDiagramNodeTemplate<KnowledgeMapNodeData> {
  readonly scale = inject(KNOWLEDGE_MAP_SCALE);
  readonly minimumZoom = NODE_SELECTION_ZOOM;
  readonly node = input.required<SimpleNode<KnowledgeMapNodeData>>();
  readonly choose = inject(KNOWLEDGE_MAP_SELECT);
  readonly isSchema = computed(() =>
    ['class', 'schema'].includes(this.node().data?.record.kind ?? ''),
  );
  readonly typeKey = computed(() =>
    this.isSchema()
      ? 'knowledgeMap.nodeType.class'
      : this.node().data?.record.kind === 'concept'
        ? 'knowledgeMap.nodeType.concept'
        : 'knowledgeMap.nodeType.entity',
  );
}

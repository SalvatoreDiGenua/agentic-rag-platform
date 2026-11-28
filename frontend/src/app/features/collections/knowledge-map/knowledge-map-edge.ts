import { Component, computed, inject, input } from '@angular/core';
import {
  Edge,
  NgDiagramBaseEdgeComponent,
  NgDiagramBaseEdgeLabelComponent,
  NgDiagramEdgeTemplate,
} from 'ng-diagram';
import { KnowledgeMapEdgeData } from './knowledge-map-layout';
import {
  KNOWLEDGE_MAP_NODE_NAME,
  KNOWLEDGE_MAP_SELECT,
  KNOWLEDGE_MAP_SCALE,
  EDGE_SELECTION_ZOOM,
} from './knowledge-map-selection';

@Component({
  selector: 'app-knowledge-map-edge',
  imports: [NgDiagramBaseEdgeComponent, NgDiagramBaseEdgeLabelComponent],
  template: `
    <ng-diagram-base-edge
      [edge]="edge()"
      [stroke]="
        edge().selected
          ? 'var(--sys-primary-dark)'
          : 'var(--sys-on-surface-muted)'
      "
      [strokeWidth]="edge().selected ? 3 : 1.5"
    >
      @if (edge().data; as data) {
        <ng-diagram-base-edge-label
          [id]="edge().id + '-label'"
          [positionOnEdge]="data.label.positionOnEdge"
        >
          <button
            type="button"
            class="edge-label"
            [disabled]="scale() < minimumZoom"
            [class.selected]="edge().selected"
            [style.width.px]="data.label.width"
            [style.height.px]="data.label.height"
            [style.transform]="
              'translate(' +
              data.label.offset.x +
              'px,' +
              data.label.offset.y +
              'px)'
            "
            [attr.aria-label]="accessibleName()"
            [attr.aria-pressed]="!!edge().selected"
            [title]="accessibleName()"
            (click)="
              $event.stopPropagation(); choose({ type: 'edge', id: edge().id })
            "
          >
            {{ data.label.text }}
          </button>
        </ng-diagram-base-edge-label>
      }
    </ng-diagram-base-edge>
  `,
  styles: `
    .edge-label {
      display: block;
      padding: 2px 8px;
      border: 1px solid var(--sys-outline-strong);
      border-radius: 4px;
      background: var(--sys-surface);
      color: var(--sys-on-surface);
      font: inherit;
      font-size: 12px;
      line-height: 20px;
      white-space: nowrap;
      overflow: hidden;
      text-overflow: ellipsis;
      cursor: pointer;
    }
    .edge-label:hover,
    .edge-label.selected {
      border-color: var(--sys-primary);
      color: var(--sys-primary-dark);
      background: var(--sys-surface-muted);
    }
    .edge-label:focus-visible {
      outline: 3px solid var(--sys-primary);
      outline-offset: 3px;
    }
  `,
})
export class KnowledgeMapEdge implements NgDiagramEdgeTemplate<KnowledgeMapEdgeData> {
  readonly scale = inject(KNOWLEDGE_MAP_SCALE);
  readonly minimumZoom = EDGE_SELECTION_ZOOM;
  readonly edge = input.required<Edge<KnowledgeMapEdgeData>>();
  readonly choose = inject(KNOWLEDGE_MAP_SELECT);
  private readonly nodeName = inject(KNOWLEDGE_MAP_NODE_NAME);
  readonly accessibleName = computed(
    () =>
      `${this.nodeName(this.edge().source)} — ${this.edge().data?.record.label} → ${this.nodeName(this.edge().target)}`,
  );
}

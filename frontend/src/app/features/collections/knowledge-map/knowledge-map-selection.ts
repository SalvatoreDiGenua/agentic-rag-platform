import { InjectionToken, type Signal } from '@angular/core';
import { MAP_EDGE_LABEL_HEIGHT, MAP_NODE_SIZE } from './knowledge-map-layout';

export type KnowledgeMapSelection = {
  type: 'node' | 'edge';
  id: string;
} | null;

export const KNOWLEDGE_MAP_SELECT = new InjectionToken<
  (selection: KnowledgeMapSelection) => void
>('knowledge map selection');
export const KNOWLEDGE_MAP_NODE_NAME = new InjectionToken<
  (id: string) => string
>('knowledge map node name');
export const KNOWLEDGE_MAP_SCALE = new InjectionToken<Signal<number>>(
  'knowledge map scale',
);
export const NODE_SELECTION_ZOOM = 24 / MAP_NODE_SIZE.height;
export const EDGE_SELECTION_ZOOM = 24 / MAP_EDGE_LABEL_HEIGHT;

import { GraphEdge, GraphNode } from '../../../api';
import { filterGraph } from './knowledge-map-filter';

const node = (id: string, label = id): GraphNode => ({
  id,
  label,
  description: '',
  kind: 'entity',
  class_ids: [],
  document_ids: [],
  evidence: [],
});
const edge = (id: string, source: string, target: string): GraphEdge => ({
  id,
  source,
  target,
  label: id,
  description: '',
  predicate: `https://example.org/${id}`,
  kind: 'relation',
  document_ids: [],
  evidence: [],
});

describe('knowledge-map filtering', () => {
  it('searches labels/URIs/predicates, includes incident endpoints and isolated nodes, and enforces drawing caps without dangling endpoints', () => {
    const nodes = [
      node('a', 'Battery'),
      node('b', 'Storage'),
      node('isolated'),
    ];
    const edges = [
      edge('supports', 'a', 'b'),
      edge('dangling', 'b', 'missing'),
    ];
    expect(
      filterGraph(nodes, edges, 'BATTERY').nodes.map((node) => node.id),
    ).toEqual(['a', 'b']);
    expect(
      filterGraph(nodes, edges, 'example.org/supports').edges,
    ).toHaveLength(1);
    expect(
      filterGraph(nodes, edges, 'isolated').nodes.map((node) => node.id),
    ).toEqual(['isolated']);
    expect(filterGraph(nodes, edges, 'unknown')).toEqual({
      nodes: [],
      edges: [],
    });
    const capped = filterGraph(
      Array.from({ length: 240 }, (_, index) => node(`${index}`)),
      Array.from({ length: 400 }, (_, index) =>
        edge(`${index}`, `${index % 240}`, '0'),
      ),
      '',
    );
    expect(capped.nodes).toHaveLength(200);
    expect(capped.edges.length).toBeLessThanOrEqual(300);
    expect(
      capped.edges.every(
        (edge) =>
          capped.nodes.some((node) => node.id === edge.source) &&
          capped.nodes.some((node) => node.id === edge.target),
      ),
    ).toBe(true);
  });
});

import { GraphEdge, GraphNode } from '../../api';
import { filterGraph, layoutGraph } from './graph-layout';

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

describe('knowledge-map layout', () => {
  it('uses stable sorted grid positions, full labels and distinct directed parallel/reverse/self paths', () => {
    const nodes = [
      node('b'),
      node(
        'a',
        'A very long node label with more than twenty eight characters',
      ),
      node('isolated'),
    ];
    const edges = [
      edge('forward', 'a', 'b'),
      edge('reverse', 'b', 'a'),
      edge('parallel', 'a', 'b'),
      edge('self', 'a', 'a'),
    ];
    const layout = layoutGraph(nodes, edges);
    expect(layout).toEqual(
      layoutGraph([...nodes].reverse(), [...edges].reverse()),
    );
    expect(layout.nodes[0].x).toBe(60);
    expect(layout.nodes[0].y).toBe(60);
    expect(layout.nodes[1].x).toBe(300);
    expect(layout.nodes[0].shortLabel).toHaveLength(28);
    expect(layout.nodes[0].label).toBe(nodes[1].label);
    expect(new Set(layout.edges.map((edge) => edge.path)).size).toBe(4);
    expect(layout.edges.find((edge) => edge.id === 'self')?.path).toContain(
      ' C ',
    );
    expect(layout.nodes.find((node) => node.id === 'isolated')).toBeDefined();
  });
  it('encloses negative control coordinates of large parallel groups and self loops', () => {
    const edges = Array.from({ length: 80 }, (_, index) =>
      edge(`edge-${index}`, index % 2 ? 'a' : 'b', index % 2 ? 'b' : 'a'),
    );
    edges.push(edge('loop', 'b', 'b'));
    const layout = layoutGraph([node('a'), node('b')], edges);
    expect(layout.minY).toBeLessThan(0);
    for (const edge of layout.edges) {
      const coordinates = edge.path.match(/-?\d+(?:\.\d+)?/g)!.map(Number);
      for (let index = 0; index < coordinates.length; index += 2) {
        expect(coordinates[index]).toBeGreaterThanOrEqual(layout.minX);
        expect(coordinates[index]).toBeLessThanOrEqual(
          layout.minX + layout.width,
        );
        expect(coordinates[index + 1]).toBeGreaterThanOrEqual(layout.minY);
        expect(coordinates[index + 1]).toBeLessThanOrEqual(
          layout.minY + layout.height,
        );
      }
    }
  });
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

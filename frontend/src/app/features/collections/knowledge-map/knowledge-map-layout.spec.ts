import type { Point, Rect } from 'ng-diagram';
import type { GraphEdge, GraphNode } from '../../../api';
import {
  layoutKnowledgeMap,
  type KnowledgeMapLayout,
} from './knowledge-map-layout';

const subclass = 'http://www.w3.org/2000/01/rdf-schema#subClassOf';
const node = (id: string, label = id): GraphNode => ({
  id,
  label,
  description: '',
  kind: 'entity',
  class_ids: [],
  document_ids: [],
  evidence: [],
});
const edge = (
  id: string,
  source: string,
  target: string,
  predicate = `https://example.org/${id}`,
): GraphEdge => ({
  id,
  source,
  target,
  predicate,
  label: id,
  description: '',
  kind: 'relation',
  document_ids: [],
  evidence: [],
});

function pointOnPath(points: Point[], fraction: number): Point {
  const lengths = points
    .slice(1)
    .map((point, index) =>
      Math.hypot(point.x - points[index].x, point.y - points[index].y),
    );
  let remaining = lengths.reduce((sum, length) => sum + length, 0) * fraction;
  for (let index = 0; index < lengths.length; index++) {
    if (remaining <= lengths[index] && lengths[index] > 0) {
      const ratio = remaining / lengths[index];
      return {
        x: points[index].x + (points[index + 1].x - points[index].x) * ratio,
        y: points[index].y + (points[index + 1].y - points[index].y) * ratio,
      };
    }
    remaining -= lengths[index];
  }
  return points[points.length - 1];
}

function labelRect(layoutEdge: KnowledgeMapLayout['edges'][number]): Rect {
  const label = layoutEdge.data.label;
  const anchor = pointOnPath(layoutEdge.points!, label.positionOnEdge);
  return {
    x: anchor.x + label.offset.x - label.width / 2,
    y: anchor.y + label.offset.y - label.height / 2,
    width: label.width,
    height: label.height,
  };
}

function expectContains(bounds: Rect, point: Point): void {
  expect(point.x).toBeGreaterThanOrEqual(bounds.x - 0.00001);
  expect(point.x).toBeLessThanOrEqual(bounds.x + bounds.width + 0.00001);
  expect(point.y).toBeGreaterThanOrEqual(bounds.y - 0.00001);
  expect(point.y).toBeLessThanOrEqual(bounds.y + bounds.height + 0.00001);
}

function expectCompleteGeometry(layout: KnowledgeMapLayout): void {
  expect(Object.values(layout.bounds).every(Number.isFinite)).toBe(true);
  for (const item of layout.nodes) {
    expect(item.size).toEqual({ width: 224, height: 88 });
    expect(item.autoSize).toBe(false);
    expect(item.draggable).toBe(false);
    expect(item.resizable).toBe(false);
    expect(item.rotatable).toBe(false);
    expectContains(layout.bounds, item.position);
    expectContains(layout.bounds, {
      x: item.position.x + 224,
      y: item.position.y + 88,
    });
  }
  for (const item of layout.edges) {
    expect(item.points!.length).toBeGreaterThanOrEqual(2);
    expect(
      item.points!.every(
        (point) => Number.isFinite(point.x) && Number.isFinite(point.y),
      ),
    ).toBe(true);
    item.points!.forEach((point) => expectContains(layout.bounds, point));
    expect(item.targetArrowhead).toBe('ng-diagram-arrow');
    expect(item.routingMode).toBe('manual');
    expect(item.routing).toBe('polyline');
    expect(item.relinkable).toBe(false);
    expect(item.data.label.positionOnEdge).toBeGreaterThanOrEqual(0);
    expect(item.data.label.positionOnEdge).toBeLessThanOrEqual(1);
    const rect = labelRect(item);
    expectContains(layout.bounds, rect);
    expectContains(layout.bounds, {
      x: rect.x + rect.width,
      y: rect.y + rect.height,
    });
  }
}

function onNodeBoundary(point: Point, rect: Rect): boolean {
  const near = (left: number, right: number) =>
    Math.abs(left - right) < 0.00001;
  return (
    point.x >= rect.x - 0.00001 &&
    point.x <= rect.x + rect.width + 0.00001 &&
    point.y >= rect.y - 0.00001 &&
    point.y <= rect.y + rect.height + 0.00001 &&
    (near(point.x, rect.x) ||
      near(point.x, rect.x + rect.width) ||
      near(point.y, rect.y) ||
      near(point.y, rect.y + rect.height))
  );
}

describe('knowledge-map ELK layout', () => {
  it('keeps full identities, isolated nodes and stable output independent of input order', async () => {
    const nodes = [
      node('https://one.example/Thing'),
      node('https://two.example/Thing'),
      node('isolated'),
    ];
    const edges = [
      edge('second', nodes[1].id, nodes[0].id),
      edge('first', nodes[0].id, nodes[1].id),
    ];
    const layout = await layoutKnowledgeMap(nodes, edges, 'documents');
    expect(layout.nodes.map((item) => item.id)).toEqual([
      'https://one.example/Thing',
      'https://two.example/Thing',
      'isolated',
    ]);
    expect(layout.edges.map((item) => item.id)).toEqual(['first', 'second']);
    expect(layout).toEqual(
      await layoutKnowledgeMap(
        [...nodes].reverse(),
        [...edges].reverse(),
        'documents',
      ),
    );
    expectCompleteGeometry(layout);
  });

  it('places ontology parents above descendants while retaining original subclass arrows and label anchors', async () => {
    const nodes = [node('child'), node('parent'), node('root')];
    const edges = [
      edge('child-parent', 'child', 'parent', subclass),
      edge('parent-root', 'parent', 'root', subclass),
    ].map((item) => ({ ...item, kind: 'subclass' }));
    const layout = await layoutKnowledgeMap(nodes, edges, 'ontology');
    const byId = new Map(layout.nodes.map((item) => [item.id, item]));
    expect(byId.get('root')!.position.y + 88 + 48).toBeLessThanOrEqual(
      byId.get('parent')!.position.y,
    );
    expect(byId.get('parent')!.position.y + 88 + 48).toBeLessThanOrEqual(
      byId.get('child')!.position.y,
    );
    for (const item of layout.edges) {
      const original = edges.find((candidate) => candidate.id === item.id)!;
      expect([item.source, item.target]).toEqual([
        original.source,
        original.target,
      ]);
      for (const [point, id] of [
        [item.points![0], item.source],
        [item.points!.at(-1)!, item.target],
      ] as const) {
        const position = byId.get(id)!.position;
        expect(
          onNodeBoundary(point, { ...position, width: 224, height: 88 }),
        ).toBe(true);
      }
    }
    expect(layout).toEqual(
      await layoutKnowledgeMap(
        [...nodes].reverse(),
        [...edges].reverse(),
        'ontology',
      ),
    );
    expectCompleteGeometry(layout);
  });

  it('preserves direction for document predicates and unrelated ontology predicates', async () => {
    for (const view of ['documents', 'ontology'] as const) {
      const layout = await layoutKnowledgeMap(
        [node('source'), node('target')],
        [edge('forward', 'source', 'target')],
        view,
      );
      expect(
        layout.nodes.find((item) => item.id === 'source')!.position.y,
      ).toBeLessThan(
        layout.nodes.find((item) => item.id === 'target')!.position.y,
      );
      expect(layout.edges[0].source).toBe('source');
      expectCompleteGeometry(layout);
    }
    const documents = await layoutKnowledgeMap(
      [node('source'), node('target')],
      [{ ...edge('subclass', 'source', 'target', subclass), kind: 'subclass' }],
      'documents',
    );
    expect(
      documents.nodes.find((item) => item.id === 'source')!.position.y,
    ).toBeLessThan(
      documents.nodes.find((item) => item.id === 'target')!.position.y,
    );
  });

  it('retains independent routes for cycles, loops, parallel and reverse assertions', async () => {
    const edges = [
      edge('ab', 'a', 'b'),
      edge('ab-parallel', 'a', 'b'),
      edge('ba', 'b', 'a'),
      edge('bc', 'b', 'c'),
      edge('ca', 'c', 'a'),
      edge('self', 'a', 'a'),
    ];
    const layout = await layoutKnowledgeMap(
      [node('a'), node('b'), node('c'), node('isolated')],
      edges,
      'documents',
    );
    expect(layout.edges).toHaveLength(6);
    expect(layout.nodes).toHaveLength(4);
    expect(
      new Set(layout.edges.map((item) => JSON.stringify(item.points))).size,
    ).toBe(6);
    for (const item of layout.edges)
      expect(item.data.record).toEqual(
        edges.find((candidate) => candidate.id === item.id),
      );
    expectCompleteGeometry(layout);
    const subclassCycle = await layoutKnowledgeMap(
      [node('a'), node('b'), node('c')],
      [
        edge('ab', 'a', 'b', subclass),
        edge('bc', 'b', 'c', subclass),
        edge('ca', 'c', 'a', subclass),
      ].map((item) => ({ ...item, kind: 'subclass' })),
      'ontology',
    );
    expect(
      subclassCycle.edges.map((item) => [item.source, item.target]),
    ).toEqual([
      ['a', 'b'],
      ['b', 'c'],
      ['c', 'a'],
    ]);
    expectCompleteGeometry(subclassCycle);
  });

  it('reserves readable label rectangles, includes shifted outer self-loop labels and retains full text', async () => {
    const longLabel = 'Very long untrusted label <script> — '.repeat(12);
    const loop = { ...edge('self', 'a', 'a'), label: longLabel };
    const layout = await layoutKnowledgeMap([node('a')], [loop], 'documents');
    const label = layout.edges[0].data.label;
    expect(label.text).toBe(longLabel);
    expect(label.width).toBe(192);
    expect(label.height).toBe(28);
    expect(Math.hypot(label.offset.x, label.offset.y)).toBeGreaterThan(0);
    const rect = labelRect(layout.edges[0]);
    const card = layout.nodes[0].position;
    expect(
      rect.x + rect.width <= card.x ||
        rect.x >= card.x + 224 ||
        rect.y + rect.height <= card.y ||
        rect.y >= card.y + 88,
    ).toBe(true);
    expectCompleteGeometry(layout);
  });

  it('does not mutate API arrays, nested provenance, or share mutable record data with its caller', async () => {
    const nodes = [node('a'), node('b')];
    nodes[0].class_ids.push('class:a');
    const edges = [edge('relation', 'a', 'b')];
    const before = structuredClone({ nodes, edges });
    const layout = await layoutKnowledgeMap(nodes, edges, 'documents');
    expect({ nodes, edges }).toEqual(before);
    layout.nodes[0].data.record.class_ids.push('changed');
    layout.edges[0].data.record.document_ids.push('changed');
    expect({ nodes, edges }).toEqual(before);
  });

  it('returns finite empty geometry and lays out disconnected zero-edge graphs', async () => {
    expect(await layoutKnowledgeMap([], [], 'documents')).toEqual({
      nodes: [],
      edges: [],
      bounds: { x: 0, y: 0, width: 0, height: 0 },
    });
    const layout = await layoutKnowledgeMap(
      [node('a'), node('b'), node('c')],
      [],
      'ontology',
    );
    expect(layout.nodes).toHaveLength(3);
    expect(layout.edges).toEqual([]);
    for (let index = 0; index < layout.nodes.length; index++) {
      for (const other of layout.nodes.slice(index + 1)) {
        const position = layout.nodes[index].position;
        const dx = Math.max(
          0,
          position.x - other.position.x - 224,
          other.position.x - position.x - 224,
        );
        const dy = Math.max(
          0,
          position.y - other.position.y - 88,
          other.position.y - position.y - 88,
        );
        expect(Math.hypot(dx, dy)).toBeGreaterThanOrEqual(48);
      }
    }
    expectCompleteGeometry(layout);
  });

  it('fits the bounded 200-node chain and every label inside the agreed mobile viewport', async () => {
    const nodes = Array.from({ length: 200 }, (_, index) =>
      node(`node-${String(index).padStart(3, '0')}`),
    );
    const edges = nodes
      .slice(1)
      .map((item, index) => edge(`edge-${index}`, nodes[index].id, item.id));
    const layout = await layoutKnowledgeMap(nodes, edges, 'documents');
    expect(layout.nodes).toHaveLength(200);
    expect(layout.edges).toHaveLength(199);
    expectCompleteGeometry(layout);
    const scale = Math.min(
      (380 - 64) / layout.bounds.width,
      (380 - 64) / layout.bounds.height,
    );
    expect(scale).toBeGreaterThanOrEqual(0.001);
    for (const item of layout.edges) {
      const rect = labelRect(item);
      expect(
        (rect.y - layout.bounds.y + rect.height) * scale,
      ).toBeLessThanOrEqual(316.00001);
      expect(
        (rect.x - layout.bounds.x + rect.width) * scale,
      ).toBeLessThanOrEqual(316.00001);
    }
  }, 15000);

  it('compacts a 13-class ontology star without losing hierarchy, spacing or assertions', async () => {
    const children = Array.from({ length: 12 }, (_, index) =>
      node(`class-${String(index).padStart(2, '0')}`),
    );
    const nodes = [node('root'), ...children];
    const edges = children.map((item, index) => ({
      ...edge(`subclass-${index}`, item.id, 'root', subclass),
      label: 'subClassOf',
      kind: 'subclass',
    }));
    const layout = await layoutKnowledgeMap(nodes, edges, 'ontology');
    expect(layout.bounds.width).toBeLessThan(2600);
    expect(layout.nodes).toHaveLength(13);
    expect(layout.edges).toHaveLength(12);
    const root = layout.nodes.find((item) => item.id === 'root')!;
    for (const item of layout.nodes.filter((item) => item.id !== 'root')) {
      expect(root.position.y + 88 + 48).toBeLessThanOrEqual(item.position.y);
    }
    for (let index = 0; index < layout.nodes.length; index++) {
      const position = layout.nodes[index].position;
      for (const other of layout.nodes.slice(index + 1)) {
        const dx = Math.max(
          0,
          position.x - other.position.x - 224,
          other.position.x - position.x - 224,
        );
        const dy = Math.max(
          0,
          position.y - other.position.y - 88,
          other.position.y - position.y - 88,
        );
        expect(Math.hypot(dx, dy)).toBeGreaterThanOrEqual(48);
      }
    }
    for (const item of layout.edges) {
      expect(item.data.record).toEqual(
        edges.find((original) => original.id === item.id),
      );
      expect([item.source, item.target]).toEqual([
        item.data.record.source,
        'root',
      ]);
    }
    expectCompleteGeometry(layout);
  });

  it('prioritizes an acyclic class hierarchy when another predicate closes a cycle', async () => {
    const nodes = [node('root'), node('parent'), node('child')];
    const edges = [
      { ...edge('parent-root', 'parent', 'root', subclass), kind: 'subclass' },
      {
        ...edge('child-parent', 'child', 'parent', subclass),
        kind: 'subclass',
      },
      edge('relation', 'child', 'root'),
    ];
    const layout = await layoutKnowledgeMap(nodes, edges, 'ontology');
    const positions = new Map(
      layout.nodes.map((item) => [item.id, item.position.y]),
    );
    expect(positions.get('root')!).toBeLessThan(positions.get('parent')!);
    expect(positions.get('parent')!).toBeLessThan(positions.get('child')!);
    for (const item of layout.edges) {
      const original = edges.find((assertion) => assertion.id === item.id)!;
      expect([item.source, item.target, item.data.record]).toEqual([
        original.source,
        original.target,
        original,
      ]);
    }
    expectCompleteGeometry(layout);
  });

  it('keeps a branching taxonomy ordered when several predicates close a mixed cycle', async () => {
    const nodes = ['root', 'parent', 'a', 'b', 'c'].map((id) => node(id));
    const edges = [
      { ...edge('parent-root', 'parent', 'root', subclass), kind: 'subclass' },
      ...['a', 'b', 'c'].flatMap((id) => [
        { ...edge(`sub-${id}`, id, 'parent', subclass), kind: 'subclass' },
        edge(`rel-${id}`, id, 'root'),
      ]),
    ];
    const layout = await layoutKnowledgeMap(nodes, edges, 'ontology');
    const positions = new Map(
      layout.nodes.map((item) => [item.id, item.position.y]),
    );
    expect(positions.get('root')!).toBeLessThan(positions.get('parent')!);
    for (const id of ['a', 'b', 'c']) {
      expect(positions.get('parent')!).toBeLessThan(positions.get(id)!);
    }
    expect(layout.edges).toHaveLength(edges.length);
    for (const item of layout.edges) {
      const original = edges.find((assertion) => assertion.id === item.id)!;
      expect([item.source, item.target, item.data.record]).toEqual([
        original.source,
        original.target,
        original,
      ]);
    }
    expectCompleteGeometry(layout);
  });

  it('rejects dangling assertions instead of silently hiding evidence', async () => {
    await expect(
      layoutKnowledgeMap(
        [node('a')],
        [edge('missing', 'a', 'absent')],
        'documents',
      ),
    ).rejects.toThrow();
  });
});

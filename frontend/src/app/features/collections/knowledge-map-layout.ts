import type { Edge, Point, Rect, SimpleNode } from 'ng-diagram';
import type { ElkExtendedEdge, ElkNode } from 'elkjs/lib/elk-api';
import type { GraphEdge, GraphNode } from '../../api';

export interface KnowledgeMapNodeData {
  record: GraphNode;
}

export interface KnowledgeMapEdgeData {
  record: GraphEdge;
  label: {
    text: string;
    width: number;
    height: number;
    positionOnEdge: number;
    offset: Point;
  };
}

export interface KnowledgeMapLayout {
  nodes: SimpleNode<KnowledgeMapNodeData>[];
  edges: Edge<KnowledgeMapEdgeData>[];
  bounds: Rect;
}

export type KnowledgeMapSelection = {
  type: 'node' | 'edge';
  id: string;
} | null;

export async function layoutKnowledgeMap(
  nodes: readonly GraphNode[],
  edges: readonly GraphEdge[],
  view: 'documents' | 'ontology',
): Promise<KnowledgeMapLayout> {
  const records = [...nodes].sort((left, right) =>
    left.id.localeCompare(right.id),
  );
  const assertions = [...edges].sort((left, right) =>
    left.id.localeCompare(right.id),
  );
  const nodeIds = new Set(records.map((record) => record.id));
  if (
    assertions.some(
      (record) => !nodeIds.has(record.source) || !nodeIds.has(record.target),
    )
  ) {
    throw new Error('Knowledge-map edge has a missing endpoint');
  }
  if (!records.length) {
    return {
      nodes: [],
      edges: [],
      bounds: { x: 0, y: 0, width: 0, height: 0 },
    };
  }

  const reversed = new Set(
    assertions
      .filter((record) => view === 'ontology' && record.kind === 'subclass')
      .map((record) => record.id),
  );
  const elementIds = new Set([
    ...nodeIds,
    ...assertions.map((record) => record.id),
  ]);
  let rootId = 'knowledge-map-root';
  while (elementIds.has(rootId)) rootId = `_${rootId}`;
  const graph: ElkNode = {
    id: rootId,
    layoutOptions: {
      'elk.algorithm': 'layered',
      'elk.direction': 'DOWN',
      'elk.edgeRouting': 'ORTHOGONAL',
      'elk.spacing.nodeNode': '48',
      'elk.spacing.componentComponent': '48',
      'elk.layered.spacing.nodeNodeBetweenLayers': '48',
      'elk.padding': '[top=32,left=32,bottom=32,right=32]',
      'elk.randomSeed': '1',
      ...(view === 'ontology'
        ? {
            'elk.layered.cycleBreaking.strategy': 'MODEL_ORDER',
            'elk.layered.layering.strategy': 'COFFMAN_GRAHAM',
            'elk.layered.layering.coffmanGraham.layerBound': '3',
          }
        : {}),
    },
    children: (view === 'ontology'
      ? taxonomyOrder(records, assertions)
      : records
    ).map((record) => ({
      id: record.id,
      width: 224,
      height: 88,
    })),
    edges: assertions.map((record) => ({
      id: record.id,
      sources: [reversed.has(record.id) ? record.target : record.source],
      targets: [reversed.has(record.id) ? record.source : record.target],
      labels: [
        {
          text: record.label,
          width: Math.max(64, Math.min(192, 7 * record.label.length + 24)),
          height: 28,
        },
      ],
    })),
  };

  // Keep ELK (including its bundled local worker shim) outside the initial app chunk.
  const { default: Elk } = await import('elkjs/lib/elk.bundled.js');
  const elk = new Elk();
  // The bundled fallback runs locally and owns no real Worker to terminate.
  const laidOut: ElkNode = await elk.layout(graph);
  const positions = new Map(laidOut.children?.map((item) => [item.id, item]));
  const routes = new Map(laidOut.edges?.map((item) => [item.id, item]));
  const resultNodes: KnowledgeMapLayout['nodes'] = records.map((record) => {
    const item = positions.get(record.id);
    return {
      id: record.id,
      position: { x: finite(item?.x), y: finite(item?.y) },
      size: { width: 224, height: 88 },
      autoSize: false,
      draggable: false,
      resizable: false,
      rotatable: false,
      type: 'knowledge-node',
      data: { record: structuredClone(record) },
    };
  });
  const rectangles: Rect[] = resultNodes.map((item) => ({
    ...item.position,
    width: 224,
    height: 88,
  }));
  const resultEdges: KnowledgeMapLayout['edges'] = assertions.map((record) => {
    const route = routes.get(record.id);
    const points = routePoints(route);
    if (reversed.has(record.id)) points.reverse();
    const label = route?.labels?.[0];
    const width = finite(label?.width);
    const height = finite(label?.height);
    const rectangle = {
      x: finite(label?.x),
      y: finite(label?.y),
      width,
      height,
    };
    const center = { x: rectangle.x + width / 2, y: rectangle.y + height / 2 };
    rectangles.push(
      rectangle,
      ...points.map((point) => ({ ...point, width: 0, height: 0 })),
    );
    return {
      id: record.id,
      source: record.source,
      target: record.target,
      type: 'knowledge-edge',
      relinkable: false,
      routing: 'polyline',
      routingMode: 'manual',
      targetArrowhead: 'ng-diagram-arrow',
      points,
      data: {
        record: structuredClone(record),
        label: {
          text: record.label,
          width,
          height,
          ...projectLabel(points, center),
        },
      },
    };
  });
  const x = Math.min(...rectangles.map((rect) => rect.x));
  const y = Math.min(...rectangles.map((rect) => rect.y));
  const right = Math.max(...rectangles.map((rect) => rect.x + rect.width));
  const bottom = Math.max(...rectangles.map((rect) => rect.y + rect.height));
  return {
    nodes: resultNodes,
    edges: resultEdges,
    bounds: { x, y, width: right - x, height: bottom - y },
  };
}

// MODEL_ORDER breaks mixed cycles along this order, keeping DAG taxonomy edges
// parent-to-child for layout. Returned assertions retain their original direction.
function taxonomyOrder(nodes: GraphNode[], edges: GraphEdge[]): GraphNode[] {
  const byId = new Map(nodes.map((item) => [item.id, item]));
  const children = new Map(nodes.map((item) => [item.id, new Set<string>()]));
  const indegree = new Map(nodes.map((item) => [item.id, 0]));
  for (const edge of edges.filter((item) => item.kind === 'subclass')) {
    const next = children.get(edge.target)!;
    if (!next.has(edge.source)) {
      next.add(edge.source);
      indegree.set(edge.source, indegree.get(edge.source)! + 1);
    }
  }
  const ready = nodes
    .filter((item) => indegree.get(item.id) === 0)
    .map((item) => item.id);
  const ordered: GraphNode[] = [];
  while (ready.length) {
    const id = ready.shift()!;
    ordered.push(byId.get(id)!);
    for (const child of children.get(id)!) {
      const count = indegree.get(child)! - 1;
      indegree.set(child, count);
      if (count === 0) ready.push(child);
    }
    ready.sort((left, right) => left.localeCompare(right));
  }
  // A cyclic taxonomy has no valid topological order. Keep its assertions and
  // deterministic canonical order rather than inventing or removing a relation.
  return ordered.length === nodes.length ? ordered : nodes;
}

function finite(value: number | undefined): number {
  if (typeof value !== 'number' || !Number.isFinite(value)) {
    throw new Error('Knowledge-map layout returned invalid geometry');
  }
  return value;
}

function routePoints(edge: ElkExtendedEdge | undefined): Point[] {
  const section = edge?.sections?.[0];
  if (
    edge?.sections?.length !== 1 ||
    !section ||
    section.incomingSections?.length ||
    section.outgoingSections?.length
  ) {
    throw new Error(
      'Knowledge-map layout returned a missing or branching edge route',
    );
  }
  return [
    section.startPoint,
    ...(section.bendPoints ?? []),
    section.endPoint,
  ].map((point) => ({ x: finite(point?.x), y: finite(point?.y) }));
}

function projectLabel(
  points: Point[],
  center: Point,
): Pick<KnowledgeMapEdgeData['label'], 'positionOnEdge' | 'offset'> {
  const lengths = points
    .slice(1)
    .map((point, index) =>
      Math.hypot(point.x - points[index].x, point.y - points[index].y),
    );
  const total = lengths.reduce((sum, length) => sum + length, 0);
  if (!Number.isFinite(total) || total <= 0)
    throw new Error('Knowledge-map layout returned a zero-length edge route');
  let travelled = 0;
  let nearest = {
    distance: Infinity,
    positionOnEdge: 0,
    offset: { x: 0, y: 0 },
  };
  for (let index = 0; index < lengths.length; index++) {
    const start = points[index];
    const dx = points[index + 1].x - start.x;
    const dy = points[index + 1].y - start.y;
    const length = lengths[index];
    if (length > 0) {
      const fraction = Math.max(
        0,
        Math.min(
          1,
          ((center.x - start.x) * dx + (center.y - start.y) * dy) /
            (length * length),
        ),
      );
      const offset = {
        x: center.x - (start.x + fraction * dx),
        y: center.y - (start.y + fraction * dy),
      };
      const distance = Math.hypot(offset.x, offset.y);
      if (distance < nearest.distance)
        nearest = {
          distance,
          positionOnEdge: (travelled + fraction * length) / total,
          offset,
        };
    }
    travelled += length;
  }
  return { positionOnEdge: nearest.positionOnEdge, offset: nearest.offset };
}

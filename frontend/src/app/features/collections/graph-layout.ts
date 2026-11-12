import { GraphEdge, GraphNode } from '../../api';

export function filterGraph(
  nodes: GraphNode[],
  edges: GraphEdge[],
  query: string,
) {
  const available = nodes.slice(0, 200);
  const ids = new Set(available.map((node) => node.id));
  const validEdges = edges
    .filter((edge) => ids.has(edge.source) && ids.has(edge.target))
    .slice(0, 300);
  const term = query.trim().toLocaleLowerCase();
  if (!term) return { nodes: available, edges: validEdges };
  const matching = new Set(
    available
      .filter((node) =>
        `${node.label} ${node.id}`.toLocaleLowerCase().includes(term),
      )
      .map((node) => node.id),
  );
  const matches = validEdges.filter(
    (edge) =>
      matching.has(edge.source) ||
      matching.has(edge.target) ||
      `${edge.label} ${edge.predicate}`.toLocaleLowerCase().includes(term),
  );
  const visible = new Set([
    ...matching,
    ...matches.flatMap((edge) => [edge.source, edge.target]),
  ]);
  return {
    nodes: available.filter((node) => visible.has(node.id)),
    edges: matches,
  };
}

export function layoutGraph(nodes: GraphNode[], edges: GraphEdge[]) {
  const columns = Math.max(1, Math.ceil(Math.sqrt(nodes.length)));
  const placed = [...nodes]
    .sort((a, b) => a.id.localeCompare(b.id))
    .map((node, index) => ({
      ...node,
      x: 60 + (index % columns) * 240,
      y: 60 + Math.floor(index / columns) * 140,
      shortLabel:
        node.label.length > 28 ? `${node.label.slice(0, 27)}…` : node.label,
    }));
  const byId = new Map(placed.map((node) => [node.id, node]));
  const groups = new Map<string, GraphEdge[]>();
  for (const edge of [...edges].sort((a, b) => a.id.localeCompare(b.id))) {
    if (!byId.has(edge.source) || !byId.has(edge.target)) continue;
    const key = JSON.stringify([edge.source, edge.target].sort());
    groups.set(key, [...(groups.get(key) ?? []), edge]);
  }
  let width = columns * 240 + 60;
  let height = Math.max(1, Math.ceil(nodes.length / columns)) * 140 + 40;
  let minX = 0;
  let minY = 0;
  const paths = [...groups.values()].flatMap((group) =>
    group.map((edge, lane) => {
      const source = byId.get(edge.source)!;
      const target = byId.get(edge.target)!;
      if (source.id === target.id) {
        const reach = 45 + lane * 18;
        width = Math.max(width, source.x + 180 + reach + 20);
        height = Math.max(height, source.y + 64 + reach + 20);
        return {
          ...edge,
          path: `M ${source.x + 180} ${source.y + 16} C ${source.x + 180 + reach} ${source.y - 30}, ${source.x + 180 + reach} ${source.y + 100}, ${source.x + 180} ${source.y + 48}`,
          labelX: source.x + 180 + reach * 0.75,
          labelY: source.y + 32,
        };
      }
      const dx = target.x - source.x,
        dy = target.y - source.y;
      const distance = Math.hypot(dx, dy);
      const offset = (lane - (group.length - 1) / 2) * 36;
      const direction = source.id < target.id ? 1 : -1;
      const cx =
        (source.x + target.x) / 2 + 90 - (dy / distance) * offset * direction;
      const cy =
        (source.y + target.y) / 2 + 32 + (dx / distance) * offset * direction;
      const boundary = (node: typeof source, x: number, y: number) => {
        const vx = x - (node.x + 90),
          vy = y - (node.y + 32);
        const ratio = Math.min(
          90 / Math.abs(vx || 0.001),
          32 / Math.abs(vy || 0.001),
        );
        return [node.x + 90 + vx * ratio, node.y + 32 + vy * ratio];
      };
      const start = boundary(source, cx, cy),
        end = boundary(target, cx, cy);
      width = Math.max(width, cx + 100);
      height = Math.max(height, cy + 60);
      minX = Math.min(minX, cx - 100);
      minY = Math.min(minY, cy - 60);
      return {
        ...edge,
        path: `M ${start[0]} ${start[1]} Q ${cx} ${cy} ${end[0]} ${end[1]}`,
        labelX: (start[0] + 2 * cx + end[0]) / 4,
        labelY: (start[1] + 2 * cy + end[1]) / 4 - 7,
      };
    }),
  );
  return {
    nodes: placed,
    edges: paths,
    minX,
    minY,
    width: width - minX,
    height: height - minY,
  };
}

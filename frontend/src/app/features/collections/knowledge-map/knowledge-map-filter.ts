import type { GraphEdge, GraphNode } from '../../../api';

export type KnowledgeMapView = 'documents' | 'ontology';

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

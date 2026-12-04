# La vista separa le asserzioni ricavate dai documenti dalle classi e relazioni
# dell'ontologia approvata.
"""Read-only graph views: document assertions and approved declarations."""

from uuid import UUID

from pydantic import BaseModel


class GraphEvidence(BaseModel):
    document_id: UUID
    document_name: str
    page_number: int
    quote: str


class GraphDocument(BaseModel):
    id: UUID
    name: str
    status: str
    snapshot_available: bool


class GraphNode(BaseModel):
    id: str
    label: str
    description: str
    kind: str
    class_ids: list[str]
    document_ids: list[UUID]
    evidence: list[GraphEvidence]


class GraphEdge(BaseModel):
    id: str
    source: str
    target: str
    label: str
    description: str
    kind: str
    predicate: str
    document_ids: list[UUID]
    evidence: list[GraphEvidence]


class CollectionGraphVisualization(BaseModel):
    collection_id: UUID
    ontology_id: UUID | None
    ontology_number: int | None
    ontology_version: str
    documents: list[GraphDocument]
    total_documents: int
    documents_truncated: bool
    nodes: list[GraphNode]
    edges: list[GraphEdge]
    ontology_nodes: list[GraphNode]
    ontology_edges: list[GraphEdge]
    truncated: bool
    warnings: list[str]

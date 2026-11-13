"""Persist asserted RDF by document using the application's SQLAlchemy session."""

from uuid import UUID

from rdflib import Graph
from sqlalchemy import case, func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from ..database.document import DocumentModel
from ..database.knowledge_graph import DocumentKnowledgeGraphModel
from .rdf import ONTOLOGY_VERSION


class GraphCorpusTooLarge(ValueError):
    pass


class GraphScopeUnavailable(ValueError):
    pass


class GraphRepository:
    def __init__(
        self,
        session: Session,
        *,
        collection_id: UUID | None = None,
        scoped: bool = False,
    ):
        self.session = session
        self.collection_id = collection_id
        self.scoped = scoped

    def replace(
        self,
        document_id: UUID,
        graph: Graph,
        *,
        ontology_version: str = ONTOLOGY_VERSION,
    ) -> None:
        """Replace one snapshot atomically as part of the caller's transaction."""
        statement = insert(DocumentKnowledgeGraphModel).values(
            document_id=document_id,
            ontology_version=ontology_version,
            asserted_turtle=graph.serialize(format="turtle"),
        )
        self.session.execute(
            statement.on_conflict_do_update(
                index_elements=[DocumentKnowledgeGraphModel.document_id],
                set_={
                    "ontology_version": statement.excluded.ontology_version,
                    "asserted_turtle": statement.excluded.asserted_turtle,
                },
            )
        )

    def get(self, document_id: UUID) -> Graph | None:
        version, _ = self._ontology()
        query = select(DocumentKnowledgeGraphModel.asserted_turtle).where(
            DocumentKnowledgeGraphModel.document_id == document_id,
            DocumentKnowledgeGraphModel.ontology_version == version,
        )
        if self.scoped:
            query = query.join(DocumentModel).where(
                DocumentModel.collection_id == self.collection_id
            )
        turtle = self.session.scalar(query)
        if turtle is None:
            return None
        return Graph().parse(data=turtle, format="turtle")

    def load_corpus(self, *, max_bytes: int) -> Graph:
        if self.scoped and self.collection_id is None:
            return Graph()
        version, ontology = self._ontology()
        ontology_bytes = len(ontology.encode("utf-8")) if ontology else 0
        if ontology_bytes > max_bytes:
            raise GraphCorpusTooLarge
        model = DocumentKnowledgeGraphModel
        if self.scoped:
            missing = self.session.scalar(
                select(DocumentModel.id)
                .outerjoin(model, model.document_id == DocumentModel.id)
                .where(
                    DocumentModel.collection_id == self.collection_id,
                    or_(model.document_id.is_(None), model.ontology_version != version),
                )
                .limit(1)
            )
            if missing is not None:
                raise GraphScopeUnavailable("graph_incompatible")
        corpus_size = func.sum(func.octet_length(model.asserted_turtle)).over()
        snapshots = select(
            case((corpus_size <= max_bytes - ontology_bytes, model.asserted_turtle))
        ).where(model.ontology_version == version)
        if self.scoped:
            snapshots = snapshots.join(DocumentModel).where(
                DocumentModel.collection_id == self.collection_id
            )
        graph = Graph(store="Oxigraph")
        for turtle in self.session.scalars(snapshots):
            if turtle is None:
                raise GraphCorpusTooLarge
            graph.parse(data=turtle, format="turtle")
        if graph and ontology:
            graph.parse(data=ontology, format="turtle")
        return graph

    def _ontology(self) -> tuple[str, str | None]:
        if not self.scoped or self.collection_id is None:
            return ONTOLOGY_VERSION, None
        from ..database.collection import CollectionModel, CollectionOntologyModel

        collection = self.session.scalar(
            select(CollectionModel)
            .where(CollectionModel.id == self.collection_id)
            .with_for_update(read=True)
        )
        if collection is None:
            raise GraphScopeUnavailable("collection_not_found")
        if collection.active_ontology_id is None:
            return ONTOLOGY_VERSION, None
        ontology = self.session.scalar(
            select(CollectionOntologyModel).where(
                CollectionOntologyModel.id == collection.active_ontology_id,
                CollectionOntologyModel.collection_id == self.collection_id,
                CollectionOntologyModel.status == "approved",
            )
        )
        if ontology is None:
            raise GraphScopeUnavailable("graph_incompatible")
        return str(ontology.id), ontology.turtle

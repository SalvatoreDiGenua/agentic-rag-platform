"""Persist asserted RDF by document using the application's SQLAlchemy session."""

from uuid import UUID

from rdflib import Graph
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from ..database.knowledge_graph import DocumentKnowledgeGraphModel
from .rdf import ONTOLOGY_VERSION


class GraphRepository:
    def __init__(self, session: Session):
        self.session = session

    def replace(self, document_id: UUID, graph: Graph) -> None:
        """Replace one snapshot atomically as part of the caller's transaction."""
        statement = insert(DocumentKnowledgeGraphModel).values(
            document_id=document_id,
            ontology_version=ONTOLOGY_VERSION,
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
        turtle = self.session.scalar(
            select(DocumentKnowledgeGraphModel.asserted_turtle).where(
                DocumentKnowledgeGraphModel.document_id == document_id,
                DocumentKnowledgeGraphModel.ontology_version == ONTOLOGY_VERSION,
            )
        )
        if turtle is None:
            return None
        return Graph().parse(data=turtle, format="turtle")

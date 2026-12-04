# Il repository persiste i grafi dei documenti e ricostruisce il corpus RDF entro il
# perimetro della raccolta.

"""Persist asserted RDF by document using the application's SQLAlchemy session."""

from collections import OrderedDict
from collections.abc import Iterable
from threading import Lock
from uuid import UUID

from rdflib import Graph
from sqlalchemy import Select, and_, case, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from ..database.collection import CollectionModel, CollectionOntologyModel
from ..database.document import DocumentModel
from ..database.knowledge_graph import DocumentKnowledgeGraphModel
from .rdf import ONTOLOGY_VERSION


class GraphCorpusTooLarge(ValueError):
    pass


class GraphScopeUnavailable(ValueError):
    pass


def select_approved_ontology(
    collection_id: UUID, ontology_id: UUID
) -> Select[tuple[CollectionOntologyModel]]:
    return select(CollectionOntologyModel).where(
        CollectionOntologyModel.id == ontology_id,
        CollectionOntologyModel.collection_id == collection_id,
        CollectionOntologyModel.status == "approved",
    )


_SnapshotSources = tuple[tuple[UUID, str], ...]
_SnapshotKey = tuple[str, str | None, _SnapshotSources]
_MAX_CACHED_SOURCE_BYTES = 4 * 1024 * 1024


def _build_graph(sources: Iterable[str | None], ontology: str | None) -> Graph:
    graph = Graph(store="Oxigraph")
    for turtle in sources:
        if turtle is None:
            raise GraphCorpusTooLarge
        graph.parse(data=turtle, format="turtle")
    if graph and ontology:
        graph.parse(data=ontology, format="turtle")
    return graph


class _ScopedCorpusCache:
    def __init__(self) -> None:
        self._lock = Lock()
        self._entries: OrderedDict[tuple[Engine, UUID], tuple[_SnapshotKey, Graph]] = (
            OrderedDict()
        )

    def load(
        self,
        engine: Engine,
        collection_id: UUID,
        version: str,
        ontology: str | None,
        sources: _SnapshotSources,
    ) -> Graph:
        byte_count = len(ontology.encode("utf-8")) if ontology else 0
        byte_count += sum(len(turtle.encode("utf-8")) for _, turtle in sources)
        if not sources or byte_count > _MAX_CACHED_SOURCE_BYTES:
            return _build_graph((turtle for _, turtle in sources), ontology)
        scope = (engine, collection_id)
        key = (version, ontology, sources)
        with self._lock:
            entry = self._entries.get(scope)
            if entry is not None and entry[0] == key:
                self._entries.move_to_end(scope)
                return entry[1]
            # Publish only a fully parsed graph. Readers keep their references
            # when a later load replaces or evicts the entry.
            graph = _build_graph((turtle for _, turtle in sources), ontology)
            # RDFLib initializes namespace bindings lazily. Do this before
            # concurrent queries can read them.
            _ = graph.namespace_manager
            self._entries[scope] = (key, graph)
            self._entries.move_to_end(scope)
            if len(self._entries) > 2:
                self._entries.popitem(last=False)
            return graph


_SCOPED_CORPUS_CACHE = _ScopedCorpusCache()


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
        version, _ = self.active_ontology()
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

    def load_corpus(
        self, *, max_bytes: int, reuse_read_only_snapshot: bool = False
    ) -> Graph:
        """Load a fresh graph unless the read-only retrieval path opts into reuse."""
        if self.scoped and self.collection_id is None:
            return Graph()
        version, ontology = self.active_ontology()
        ontology_bytes = len(ontology.encode("utf-8")) if ontology else 0
        if ontology_bytes > max_bytes:
            raise GraphCorpusTooLarge
        if self.scoped and self.collection_id is not None:
            sources = self._read_scoped_corpus(version, max_bytes - ontology_bytes)
            if reuse_read_only_snapshot and isinstance(
                bind := self.session.get_bind(), Engine
            ):
                return _SCOPED_CORPUS_CACHE.load(
                    bind, self.collection_id, version, ontology, sources
                )
            return _build_graph((turtle for _, turtle in sources), ontology)

        model = DocumentKnowledgeGraphModel
        corpus_size = func.sum(func.octet_length(model.asserted_turtle)).over()
        snapshots = select(
            case((corpus_size <= max_bytes - ontology_bytes, model.asserted_turtle))
        ).where(model.ontology_version == version)
        return _build_graph(self.session.scalars(snapshots), ontology)

    def _read_scoped_corpus(self, version: str, max_bytes: int) -> _SnapshotSources:
        model = DocumentKnowledgeGraphModel
        complete = func.count(model.document_id).over() == func.count().over()
        size = func.sum(func.octet_length(model.asserted_turtle)).over()
        # A single statement gives these window checks and the Turtle payload
        # the same PostgreSQL snapshot, even during concurrent writes.
        statement = (
            select(
                DocumentModel.id,
                complete,
                case((and_(complete, size <= max_bytes), model.asserted_turtle)),
            )
            .outerjoin(
                model,
                and_(
                    model.document_id == DocumentModel.id,
                    model.ontology_version == version,
                ),
            )
            .where(DocumentModel.collection_id == self.collection_id)
            .order_by(DocumentModel.id)
        )
        sources = []
        for document_id, is_complete, turtle in self.session.execute(statement):
            if not is_complete:
                raise GraphScopeUnavailable("graph_incompatible")
            if turtle is None:
                raise GraphCorpusTooLarge
            sources.append((document_id, turtle))
        return tuple(sources)

    def active_ontology(self) -> tuple[str, str | None]:
        """Return the snapshot version and Turtle for this repository's scope."""
        if not self.scoped or self.collection_id is None:
            return ONTOLOGY_VERSION, None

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
            select_approved_ontology(self.collection_id, collection.active_ontology_id)
        )
        if ontology is None:
            raise GraphScopeUnavailable("graph_incompatible")
        return str(ontology.id), ontology.turtle

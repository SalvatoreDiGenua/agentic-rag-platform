# Il servizio applica le regole per i metadati delle raccolte e per il passaggio da
# bozza a ontologia attiva.

from uuid import UUID, uuid4

from sqlalchemy import func, select, update

from ..database.collection import CollectionModel, CollectionOntologyModel
from ..knowledge_graph.domain_ontology import compile_ontology
from ..knowledge_graph.ontology_validation import validate_ontology
from ..models.collection import CollectionCreate, CollectionUpdate
from ..models.ontology import OntologyProposal, OntologySchema
from ..repositories.collection import (
    BASE_SAMPLE_POLICY,
    DIVERSE_SAMPLE_POLICY,
    CollectionRepository,
)


class CollectionService:
    def __init__(
        self, repository: CollectionRepository, *, validate_shacl: bool = False
    ):
        self.repository = repository
        self.session = repository.session
        self.validate_shacl = validate_shacl

    def list(self):
        return self.repository.list()

    def get(self, collection_id: UUID):
        return self.repository.response(self.repository.get(collection_id))

    def create(self, payload: CollectionCreate):
        # Empty creation form placeholders leave smart fields available. PATCH
        # still treats an explicit empty value as the user's intentional edit.
        manual = sorted(
            field for field in payload.model_fields_set if getattr(payload, field)
        )
        row = CollectionModel(
            name=payload.name or "Untitled collection",
            description=payload.description,
            keywords=payload.keywords,
            manual_fields=manual,
            name_source="manual" if payload.name else "automatic",
        )
        self.session.add(row)
        self.session.commit()
        return self.repository.response(row)

    def update(self, collection_id: UUID, payload: CollectionUpdate):
        row = self.repository.get(collection_id, lock=True)
        values = payload.model_dump(exclude_unset=True)
        for key, value in values.items():
            setattr(row, key, value)
        row.manual_fields = sorted(set(row.manual_fields) | values.keys())
        if "name" in values:
            row.name_source = "manual"
        self.session.commit()
        return self.repository.response(row)

    def delete(self, collection_id: UUID) -> bool:
        self.session.delete(self.repository.get(collection_id, lock=True))
        self.session.commit()
        return True

    def documents(self, collection_id: UUID):
        return self.repository.documents(collection_id)

    def queue_metadata(self, collection_id: UUID, *, explicit: bool = False):
        row = self.repository.get(collection_id, lock=True)
        # Upload refreshes automatic fields only. An explicit request is allowed
        # even if every field is manual, but never overwrites manual values.
        self.repository.stage_metadata(row, explicit=explicit)
        self.session.commit()
        return self.repository.response(row)

    def queue_ontology(self, collection_id: UUID):
        row = self.repository.get(collection_id, lock=True)
        self.repository.stage_job(row, "ontology")
        self.session.commit()
        return self.repository.response(row)

    def queue_reindex(self, collection_id: UUID):
        row = self.repository.get(collection_id, lock=True)
        self.repository.stage_job(row, "reindex")
        self.session.commit()
        return self.repository.response(row)

    def ontologies(self, collection_id: UUID):
        self.repository.get(collection_id)
        return [
            OntologyProposal.model_validate(row)
            for row in self.session.scalars(
                select(CollectionOntologyModel)
                .where(CollectionOntologyModel.collection_id == collection_id)
                .order_by(CollectionOntologyModel.version.desc())
            )
        ]

    def edit_ontology(
        self, collection_id: UUID, ontology_id: UUID, schema: OntologySchema
    ):
        self.repository.get(collection_id, lock=True)
        row = self.repository.ontology(collection_id, ontology_id)
        if row.status != "draft":
            raise ValueError("Only draft ontologies can be edited.")
        self.repository.validate_evidence(
            collection_id,
            schema,
            required=row.generation_metadata.get("sample_policy")
            == DIVERSE_SAMPLE_POLICY,
        )
        row.schema_json = schema.model_dump(mode="json")
        row.turtle = compile_ontology(schema, collection_id)
        self.session.commit()
        return OntologyProposal.model_validate(row)

    def approve(self, collection_id: UUID, ontology_id: UUID):
        collection = self.repository.get(collection_id, lock=True)
        row = self.repository.ontology(collection_id, ontology_id)
        if row.status != "draft":
            raise ValueError("Only draft ontologies can be approved.")
        schema = OntologySchema.model_validate(row.schema_json)
        require_evidence = (
            row.generation_metadata.get("sample_policy") == DIVERSE_SAMPLE_POLICY
        )
        self.repository.validate_evidence(
            collection_id, schema, required=require_evidence
        )
        turtle = compile_ontology(schema, collection_id)
        if self.validate_shacl:
            validate_ontology(
                turtle, schema, collection_id, require_evidence=require_evidence
            )
        row.turtle = turtle
        self.session.execute(
            update(CollectionOntologyModel)
            .where(
                CollectionOntologyModel.collection_id == collection_id,
                CollectionOntologyModel.status == "approved",
            )
            .values(status="superseded")
        )
        row.status = "approved"
        collection.active_ontology_id = row.id
        # Invalidates in-flight proposals and graph rebuilds atomically.
        self.repository.stage_job(collection, "reindex")
        proposal_job = self.repository.locked_job(collection_id, "ontology")
        if proposal_job is not None and proposal_job.status in {
            "pending",
            "processing",
        }:
            proposal_job.revision = uuid4()
            proposal_job.status = "ready"
            proposal_job.lease_token = None
            proposal_job.lease_until = None
        collection.ontology_status = "ready"
        self.session.commit()
        return self.repository.response(collection)

    def reject(self, collection_id: UUID, ontology_id: UUID):
        collection = self.repository.get(collection_id, lock=True)
        row = self.repository.ontology(collection_id, ontology_id)
        if row.status != "draft":
            raise ValueError("Only draft ontologies can be rejected.")
        row.status = "rejected"
        self.session.commit()
        return self.repository.response(collection)

    def store_proposal(
        self,
        collection_id: UUID,
        schema: OntologySchema,
        *,
        sample_metadata: dict[str, int | str] | None = None,
    ) -> CollectionOntologyModel:
        self.repository.get(collection_id, lock=True)
        generation_metadata = {
            "source": "structured_model",
            "sample_policy": BASE_SAMPLE_POLICY,
        } | (sample_metadata or {})
        self.repository.validate_evidence(
            collection_id,
            schema,
            required=generation_metadata["sample_policy"] == DIVERSE_SAMPLE_POLICY,
        )
        version = (
            self.session.scalar(
                select(func.max(CollectionOntologyModel.version)).where(
                    CollectionOntologyModel.collection_id == collection_id
                )
            )
            or 0
        ) + 1
        row = CollectionOntologyModel(
            collection_id=collection_id,
            version=version,
            schema_json=schema.model_dump(mode="json"),
            turtle=compile_ontology(schema, collection_id),
            generation_metadata=generation_metadata,
        )
        self.session.add(row)
        return row

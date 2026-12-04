# Il confronto tra schemi vuoti e popolati verifica che il bootstrap aggiunga gli
# oggetti richiesti senza perdere le righe già presenti.

"""Verify additive bootstrap on empty and populated isolated PostgreSQL schemas."""

import argparse
import json
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from sqlalchemy import create_engine, inspect, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from app.database.collection import CollectionModel
from app.database.document import DocumentModel
from app.database.initialize_db import Base, create_tables


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database-url", required=True)
    args = parser.parse_args()
    if not (make_url(args.database_url).database or "").startswith("usability_"):
        raise SystemExit("An isolated usability_* database is required.")
    admin = create_engine(args.database_url)
    added = {
        "document_ingestion_jobs",
        "document_graph_work",
        "document_graph_extraction_checkpoints",
    }
    results = []
    for populated in (False, True):
        schema = "bootstrap_" + uuid4().hex
        with admin.begin() as connection:
            connection.execute(text(f'CREATE SCHEMA "{schema}"'))
        engine = create_engine(
            args.database_url,
            connect_args={"options": f"-csearch_path={schema},public"},
        ).execution_options(schema_translate_map={None: schema})
        if populated:
            with engine.begin() as connection:
                Base.metadata.create_all(
                    connection,
                    tables=[
                        t for t in Base.metadata.sorted_tables if t.name not in added
                    ],
                )
            with Session(engine) as session, session.begin():
                collection = CollectionModel(name="Bootstrap sentinel")
                session.add(collection)
                session.flush()
                document_id = uuid4()
                session.add(
                    DocumentModel(
                        id=document_id,
                        name="sentinel.pdf",
                        content=b"%PDF-sentinel",
                        collection_id=collection.id,
                    )
                )
            before = {
                table: [
                    c["name"] for c in inspect(engine).get_columns(table, schema=schema)
                ]
                for table in inspect(engine).get_table_names(schema=schema)
            }
        with patch("app.database.initialize_db.get_engine", return_value=engine):
            create_tables()
            create_tables()
        actual = set(inspect(engine).get_table_names(schema=schema))
        assert added <= actual
        if populated:
            for table, columns in before.items():
                assert columns == [
                    c["name"] for c in inspect(engine).get_columns(table, schema=schema)
                ]
            with Session(engine) as session:
                row = session.get(DocumentModel, document_id)
                assert row.name == "sentinel.pdf" and row.content == b"%PDF-sentinel"
                assert (
                    session.scalar(select(CollectionModel.name)) == "Bootstrap sentinel"
                )
        results.append(
            {
                "populated": populated,
                "passes": 2,
                "tables": len(actual),
                "existing_rows_and_columns_preserved": populated,
            }
        )
        engine.dispose()
    destination = Path("../docs/audits/2026-11-12-bootstrap.json")
    destination.write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(json.dumps(results))


if __name__ == "__main__":
    main()

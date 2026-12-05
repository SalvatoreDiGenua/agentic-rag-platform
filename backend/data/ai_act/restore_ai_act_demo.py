# Il ripristino importa vettori, grafo e conversazioni in un'unica transazione PostgreSQL.
"""Add the preindexed AI Act demo collection to a Compose database."""

import argparse
import errno
import gzip
import subprocess
import sys
from pathlib import Path

DEMO_DIR = Path(__file__).resolve().parent
BACKEND = DEMO_DIR.parents[1]
REPOSITORY = BACKEND.parent
SEED = DEMO_DIR / "demo_vector.sql.gz"
GRAPH_SEED = DEMO_DIR / "demo_graph.json"
CONVERSATION_SEED = DEMO_DIR / "demo_conversations.json"
IMPORT_CONVERSATIONS = DEMO_DIR / "seed_conversations.sql"
PREPARE_STAGE = """
CREATE TEMP TABLE collections (LIKE public.collections) ON COMMIT DROP;
CREATE TEMP TABLE documents (LIKE public.documents) ON COMMIT DROP;
ALTER TABLE pg_temp.documents ADD COLUMN IF NOT EXISTS embedding_model text;
CREATE TEMP TABLE document_pages (LIKE public.document_pages) ON COMMIT DROP;
CREATE TEMP TABLE document_chunks (LIKE public.document_chunks) ON COMMIT DROP;
CREATE TEMP TABLE demo_graph_fixture (payload jsonb NOT NULL) ON COMMIT DROP;
CREATE TEMP TABLE demo_conversation_fixture (
    payload jsonb NOT NULL CHECK ((
        jsonb_typeof(payload->'turns') = 'array'
        AND jsonb_array_length(payload->'turns') > 0
        AND jsonb_typeof(payload->'sources') = 'array'
    ) IS TRUE)
) ON COMMIT DROP;
"""
IMPORT_STAGE = """
CREATE TEMP TABLE seed_ids (old_id uuid PRIMARY KEY, new_id uuid NOT NULL) ON COMMIT DROP;
INSERT INTO pg_temp.seed_ids
SELECT ids.*
FROM pg_temp.demo_graph_fixture AS fixture
CROSS JOIN LATERAL jsonb_to_recordset(fixture.payload->'ids') AS ids(old_id uuid, new_id uuid);

INSERT INTO pg_temp.seed_ids
SELECT old_id, uuidv4()
FROM (
    SELECT id AS old_id FROM pg_temp.collections
    UNION SELECT id FROM pg_temp.documents
    UNION SELECT id FROM pg_temp.document_pages
    UNION SELECT id FROM pg_temp.document_chunks
) AS ids
ON CONFLICT (old_id) DO NOTHING;

UPDATE pg_temp.collections AS c
SET id = (SELECT new_id FROM pg_temp.seed_ids WHERE old_id = c.id);
UPDATE pg_temp.documents AS d
SET id = (SELECT new_id FROM pg_temp.seed_ids WHERE old_id = d.id),
    collection_id = (SELECT new_id FROM pg_temp.seed_ids WHERE old_id = d.collection_id);
UPDATE pg_temp.document_pages AS p
SET id = (SELECT new_id FROM pg_temp.seed_ids WHERE old_id = p.id),
    document_id = (SELECT new_id FROM pg_temp.seed_ids WHERE old_id = p.document_id);
UPDATE pg_temp.document_chunks AS c
SET id = (SELECT new_id FROM pg_temp.seed_ids WHERE old_id = c.id),
    page_id = (SELECT new_id FROM pg_temp.seed_ids WHERE old_id = c.page_id),
    parent_id = (SELECT new_id FROM pg_temp.seed_ids WHERE old_id = c.parent_id),
    source_spans = COALESCE((
        SELECT jsonb_agg(
            jsonb_set(span.value, '{page_id}', to_jsonb(ids.new_id)) ORDER BY span.ordinal
        )
        FROM jsonb_array_elements(c.source_spans) WITH ORDINALITY AS span(value, ordinal)
        LEFT JOIN pg_temp.seed_ids AS ids ON ids.old_id = (span.value->>'page_id')::uuid
    ), '[]'::jsonb);

LOCK TABLE public.collections IN SHARE ROW EXCLUSIVE MODE;
UPDATE pg_temp.collections AS c
SET name = c.name || ' (' || c.id::text || ')'
WHERE EXISTS (SELECT 1 FROM public.collections AS existing WHERE existing.name = c.name);

INSERT INTO public.collections SELECT * FROM pg_temp.collections;
DO $$
BEGIN
    IF EXISTS (
        SELECT 1 FROM pg_catalog.pg_attribute
        WHERE attrelid = 'public.documents'::regclass
          AND attname = 'embedding_model' AND NOT attisdropped
    ) THEN
        INSERT INTO public.documents
            (id, name, collection_id, content, uploaded_at, embedding_model)
        -- Earlier ingestion runs did not record the model for every PDF in this archive.
        SELECT id, name, collection_id, content, uploaded_at,
               COALESCE(embedding_model, 'jina-ai/jina-embeddings-v5-text-small')
        FROM pg_temp.documents;
    ELSE
        INSERT INTO public.documents (id, name, collection_id, content, uploaded_at)
        SELECT id, name, collection_id, content, uploaded_at
        FROM pg_temp.documents;
    END IF;
END;
$$;
INSERT INTO public.document_pages SELECT * FROM pg_temp.document_pages;
INSERT INTO public.document_chunks SELECT * FROM pg_temp.document_chunks;

INSERT INTO public.collection_ontologies
    (id, collection_id, version, status, schema_json, turtle, generation_metadata)
SELECT ontology.id, ontology.collection_id, 1, 'approved', ontology.schema_json,
       ontology.turtle, '{"source":"ai_act_demo","simulated":true}'::jsonb
FROM pg_temp.demo_graph_fixture AS fixture
CROSS JOIN LATERAL jsonb_to_record(fixture.payload->'ontology')
    AS ontology(id uuid, collection_id uuid, schema_json jsonb, turtle text);

INSERT INTO public.document_knowledge_graphs (document_id, ontology_version, asserted_turtle)
SELECT snapshot.document_id, fixture.payload->'ontology'->>'id', snapshot.turtle
FROM pg_temp.demo_graph_fixture AS fixture
CROSS JOIN LATERAL jsonb_to_recordset(fixture.payload->'snapshots')
    AS snapshot(document_id uuid, turtle text);

UPDATE public.collections AS c
SET active_ontology_id = (fixture.payload->'ontology'->>'id')::uuid,
    ontology_status = 'ready',
    reindex_status = 'ready',
    description = concat_ws(' ', c.description, 'Ontologia e grafo dimostrativi simulati.')
FROM pg_temp.demo_graph_fixture AS fixture
WHERE c.id = (fixture.payload->'ontology'->>'collection_id')::uuid;

"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--project-name", help="Nome del progetto se Compose è stato avviato con -p."
    )
    args = parser.parse_args()
    if not __package__:
        sys.path.insert(0, str(BACKEND))
    from data.ai_act.ai_act_demo_graph import graph_seed_sql

    graph_sql = graph_seed_sql(GRAPH_SEED)
    conversation_payload = CONVERSATION_SEED.read_bytes().hex()
    conversation_sql = (
        "\nINSERT INTO pg_temp.demo_conversation_fixture VALUES ("
        f"convert_from(decode('{conversation_payload}', 'hex'), 'UTF8')::jsonb);\n"
    ).encode()
    command = ["docker", "compose", "--file", str(REPOSITORY / "docker-compose.yml")]
    if args.project_name:
        command.extend(["--project-name", args.project_name])
    command.extend(
        [
            "exec",
            "-T",
            "db",
            "sh",
            "-c",
            'exec psql --username="$POSTGRES_USER" --dbname="$POSTGRES_DB" "$@"',
            "psql",
            "--no-psqlrc",
            "--set=ON_ERROR_STOP=1",
            "--single-transaction",
            "--command",
            PREPARE_STAGE,
            "--file=-",
            "--command",
            IMPORT_STAGE
            + IMPORT_CONVERSATIONS.read_text(encoding="utf-8")
            + "\nSELECT name AS raccolta_importata, id FROM pg_temp.collections;",
        ]
    )
    # Invia il dump compresso a psql per righe e carica i dati prima nelle tabelle temporanee.
    with (
        gzip.open(SEED, "rb") as source,
        subprocess.Popen(command, cwd=REPOSITORY, stdin=subprocess.PIPE) as process,
    ):
        assert process.stdin is not None
        try:
            with process.stdin:
                for line in source:
                    if line.startswith(
                        (
                            b"INSERT INTO public.collections ",
                            b"INSERT INTO public.documents ",
                            b"INSERT INTO public.document_pages ",
                            b"INSERT INTO public.document_chunks ",
                        )
                    ):
                        line = line.replace(
                            b"INSERT INTO public.", b"INSERT INTO pg_temp.", 1
                        )
                    process.stdin.write(line)
                process.stdin.write(graph_sql)
                process.stdin.write(conversation_sql)
        except OSError as exc:
            # On Windows closing a pipe after psql exits can raise EINVAL.
            if exc.errno not in (errno.EPIPE, errno.EINVAL):
                process.kill()
                raise
            if not (return_code := process.wait()):
                raise
            raise SystemExit(return_code) from None
        except BaseException:
            process.kill()
            raise
        return_code = process.wait()
    if return_code:
        raise SystemExit(return_code)


if __name__ == "__main__":
    main()

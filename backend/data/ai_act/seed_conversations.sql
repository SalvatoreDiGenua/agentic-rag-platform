-- Map the API capture's source UUIDs to the freshly imported corpus.
CREATE TEMP TABLE demo_source_ids (
    old_id uuid PRIMARY KEY,
    new_id uuid NOT NULL
) ON COMMIT DROP;

INSERT INTO pg_temp.demo_source_ids (old_id, new_id)
SELECT source.id,
       CASE source.kind WHEN 'document' THEN doc.id WHEN 'page' THEN page.id
                        WHEN 'chunk' THEN chunk.id END
FROM pg_temp.demo_conversation_fixture AS fixture
CROSS JOIN LATERAL jsonb_to_recordset(fixture.payload->'sources')
    AS source(id uuid, kind text, document text, page integer, chunk_index integer, sha256 text)
LEFT JOIN pg_temp.documents AS doc
    ON doc.name = source.document
    AND (source.kind <> 'document' OR encode(sha256(doc.content), 'hex') = source.sha256)
LEFT JOIN pg_temp.document_pages AS page
    ON page.document_id = doc.id AND page.page_number = source.page
    AND (source.kind <> 'page' OR encode(sha256(convert_to(page.text, 'UTF8')), 'hex') = source.sha256)
LEFT JOIN pg_temp.document_chunks AS chunk
    ON chunk.page_id = page.id AND chunk.chunk_index = source.chunk_index
    AND encode(sha256(convert_to(chunk.text, 'UTF8')), 'hex') = source.sha256;

-- Tool arguments/results are persisted strings, including UUIDs embedded in text.
CREATE FUNCTION pg_temp.remap_demo_sources(value text) RETURNS text LANGUAGE plpgsql AS $$
DECLARE
    source record;
BEGIN
    FOR source IN
        SELECT DISTINCT ids.old_id, ids.new_id
        FROM regexp_matches(value, '([0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12})', 'g') AS match
        JOIN pg_temp.demo_source_ids AS ids ON ids.old_id = match[1]::uuid
    LOOP
        value := replace(value, source.old_id::text, source.new_id::text);
    END LOOP;
    RETURN value;
END;
$$;

CREATE TEMP TABLE demo_chats ON COMMIT DROP AS
SELECT uuidv4() AS conversation_id, (item.payload->>'created_at')::timestamptz AS created_at,
       jsonb_build_array(item.payload) || COALESCE(item.payload->'followups', '[]'::jsonb) AS turns
FROM pg_temp.demo_conversation_fixture AS fixture
CROSS JOIN LATERAL jsonb_array_elements(fixture.payload->'turns') AS item(payload);

CREATE TEMP TABLE demo_turns ON COMMIT DROP AS
SELECT chat.conversation_id, item.ordinal, uuidv4() AS assistant_id,
       turn.question, turn.answer, turn.agent_type, turn.verification_status,
       turn.user_created_at, turn.assistant_created_at,
       turn.resources, turn.tool_activity
FROM pg_temp.demo_chats AS chat
CROSS JOIN LATERAL jsonb_array_elements(chat.turns) WITH ORDINALITY AS item(payload, ordinal)
CROSS JOIN LATERAL jsonb_to_record(item.payload) AS turn(
    question text, answer text, agent_type text, verification_status text,
    user_created_at timestamptz, assistant_created_at timestamptz,
    resources jsonb, tool_activity jsonb
);

DO $$
BEGIN
    IF EXISTS (
        SELECT 1
        FROM (
            SELECT DISTINCT ON (conversation_id) verification_status, resources
            FROM pg_temp.demo_turns
            ORDER BY conversation_id, ordinal DESC
        ) AS final
        WHERE final.verification_status IS DISTINCT FROM 'verified'
           OR (jsonb_array_length(final.resources) > 0) IS NOT TRUE
    ) THEN
        RAISE EXCEPTION 'Each demo conversation must end with a verified answer and citations.';
    END IF;
END;
$$;

INSERT INTO public.conversations (id, collection_id, created_at)
SELECT turn.conversation_id, collection.id, turn.created_at
FROM pg_temp.demo_chats AS turn CROSS JOIN pg_temp.collections AS collection;

INSERT INTO public.conversation_messages (conversation_id, role, content, created_at)
SELECT conversation_id, 'user', question, user_created_at
FROM pg_temp.demo_turns;

INSERT INTO public.conversation_messages
    (id, conversation_id, role, content, created_at, verification_status, agent_type)
SELECT assistant_id, conversation_id, 'assistant', pg_temp.remap_demo_sources(answer),
       assistant_created_at, verification_status, agent_type
FROM pg_temp.demo_turns;

-- Missing chunk mappings and mismatched source excerpts abort the whole restore.
CREATE TEMP TABLE demo_citation_links (
    message_id uuid NOT NULL,
    chunk_id uuid NOT NULL,
    score double precision NOT NULL
) ON COMMIT DROP;

INSERT INTO pg_temp.demo_citation_links (message_id, chunk_id, score)
SELECT turn.assistant_id, matched.id, resource.score
FROM pg_temp.demo_turns AS turn
CROSS JOIN LATERAL jsonb_to_recordset(turn.resources)
    AS resource(chunk_id uuid, document_id uuid, page_id uuid, page_number integer,
                text text, score double precision)
LEFT JOIN pg_temp.demo_source_ids AS doc ON doc.old_id = resource.document_id
LEFT JOIN pg_temp.demo_source_ids AS cited_page ON cited_page.old_id = resource.page_id
LEFT JOIN pg_temp.demo_source_ids AS chunk_id ON chunk_id.old_id = resource.chunk_id
LEFT JOIN pg_temp.document_chunks AS matched
    ON matched.id = chunk_id.new_id
    AND EXISTS (
        SELECT 1 FROM pg_temp.document_pages AS page
        WHERE page.id = matched.page_id AND page.document_id = doc.new_id
    )
    AND EXISTS (
        SELECT 1 FROM pg_temp.document_pages AS page
        WHERE page.id = cited_page.new_id
          AND page.document_id = doc.new_id
          AND page.page_number = resource.page_number
          AND (
              (matched.source_spans = '[]'::jsonb AND matched.page_id = page.id
               AND matched.text = resource.text)
              OR EXISTS (
                  SELECT 1
                  FROM jsonb_to_recordset(matched.source_spans) AS span(
                      page_id uuid, page_number integer, text text, start_offset integer, end_offset integer
                  )
                  WHERE span.page_id = page.id AND span.page_number = page.page_number
                    AND span.text = resource.text
                    AND substr(page.text, span.start_offset + 1, span.end_offset - span.start_offset) = span.text
              )
        )
    );

-- History returns one fragment per cited page, while persistence links each chunk once.
INSERT INTO public.conversation_message_chunks (message_id, chunk_id, score)
SELECT DISTINCT message_id, chunk_id, score
FROM pg_temp.demo_citation_links;

INSERT INTO public.conversation_message_tool_traces (message_id, steps)
SELECT assistant_id, pg_temp.remap_demo_sources(tool_activity::text)::jsonb
FROM pg_temp.demo_turns
WHERE jsonb_array_length(tool_activity) > 0;

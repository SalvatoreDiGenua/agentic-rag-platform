CREATE TEMP TABLE demo_turns ON COMMIT DROP AS
SELECT fixture.ordinal, uuidv4() AS conversation_id, uuidv4() AS assistant_id,
       fixture.turn->>'question' AS question, fixture.turn->>'answer' AS answer,
       fixture.turn->'evidence' AS evidence,
       transaction_timestamp() - interval '1 minute'
           + fixture.ordinal * interval '1 second' AS created_at
FROM pg_temp.demo_conversation_fixture
CROSS JOIN LATERAL jsonb_array_elements(payload)
    WITH ORDINALITY AS fixture(turn, ordinal);

CREATE TEMP TABLE demo_citation_links (
    message_id uuid NOT NULL,
    chunk_id uuid NOT NULL
) ON COMMIT DROP;

-- A missing anchor aborts the same transaction that imports the collection.
INSERT INTO pg_temp.demo_citation_links
SELECT turn.assistant_id, matched.chunk_id
FROM pg_temp.demo_turns AS turn
CROSS JOIN LATERAL jsonb_to_recordset(turn.evidence)
    AS required(document text, page integer, quote text)
LEFT JOIN LATERAL (
    SELECT chunk.id AS chunk_id
    FROM pg_temp.documents AS document
    JOIN pg_temp.document_pages AS home ON home.document_id = document.id
    JOIN pg_temp.document_chunks AS chunk ON chunk.page_id = home.id
    CROSS JOIN LATERAL jsonb_to_recordset(chunk.source_spans)
        AS span(page_id uuid, page_number integer, text text, start_offset integer, end_offset integer)
    JOIN pg_temp.document_pages AS page
        ON page.id = span.page_id AND page.document_id = document.id
    WHERE document.name = required.document
      AND page.page_number = required.page AND span.page_number = required.page
      AND strpos(
          regexp_replace(lower(span.text), '[[:space:]]+', '', 'g'),
          regexp_replace(lower(required.quote), '[[:space:]]+', '', 'g')
      ) > 0
      AND substr(page.text, span.start_offset + 1, span.end_offset - span.start_offset) = span.text
    ORDER BY jsonb_array_length(chunk.source_spans), (chunk.embedding IS NULL),
             length(span.text), span.start_offset, chunk.id
    LIMIT 1
) AS matched ON true;

INSERT INTO public.conversations (id, collection_id, created_at)
SELECT turn.conversation_id, collection.id, turn.created_at
FROM pg_temp.demo_turns AS turn CROSS JOIN pg_temp.collections AS collection;

INSERT INTO public.conversation_messages (conversation_id, role, content, created_at)
SELECT conversation_id, 'user', question, created_at
FROM pg_temp.demo_turns;

-- These answers were authored for the demo. No agent or verifier ran.
INSERT INTO public.conversation_messages (id, conversation_id, role, content, created_at)
SELECT assistant_id, conversation_id, 'assistant', answer, created_at + interval '1 millisecond'
FROM pg_temp.demo_turns;

INSERT INTO public.conversation_message_chunks (message_id, chunk_id, score)
SELECT DISTINCT message_id, chunk_id, 0.0
FROM pg_temp.demo_citation_links;

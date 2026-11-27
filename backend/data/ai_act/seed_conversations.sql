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
    chunk_id uuid NOT NULL,
    document_name text NOT NULL,
    page_id uuid NOT NULL,
    page_number integer NOT NULL,
    anchor text NOT NULL,
    excerpt text NOT NULL
) ON COMMIT DROP;

-- A missing anchor aborts the same transaction that imports the collection.
INSERT INTO pg_temp.demo_citation_links
SELECT turn.assistant_id, matched.chunk_id, required.document,
       matched.page_id, required.page, required.quote, matched.excerpt
FROM pg_temp.demo_turns AS turn
CROSS JOIN LATERAL jsonb_to_recordset(turn.evidence)
    AS required(document text, page integer, quote text)
LEFT JOIN LATERAL (
    SELECT chunk.id AS chunk_id, page.id AS page_id, span.text AS excerpt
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

-- Reconstruct public activity from the source matches resolved by this import.
WITH sources AS (
    SELECT DISTINCT message_id, chunk_id, document_name, page_id, page_number, excerpt
    FROM pg_temp.demo_citation_links
), retrieved AS (
    SELECT message_id,
           jsonb_agg(DISTINCT chunk_id) AS chunk_ids,
           string_agg(
               format('[chunk_id: %s | Documento: %s | pagina: %s | id pagina: %s]%s%s',
                      chunk_id, document_name, page_number, page_id, E'\n', excerpt),
               E'\n\n' ORDER BY document_name, page_number, chunk_id
           ) AS matches,
           count(DISTINCT (document_name, page_number)) AS page_count
    FROM sources
    GROUP BY message_id
), pages AS (
    SELECT message_id, document_name, page_id, page_number,
           string_agg(DISTINCT excerpt, E'\n\n' ORDER BY excerpt) AS excerpts
    FROM sources
    GROUP BY message_id, document_name, page_id, page_number
), checked AS (
    SELECT message_id, count(*) AS anchor_count,
           string_agg(
               format('- %s, p. %s — «%s»', document_name, page_number, anchor),
               E'\n' ORDER BY document_name, page_number, anchor
           ) AS anchors
    FROM pg_temp.demo_citation_links
    GROUP BY message_id
), steps AS (
    SELECT turn.assistant_id AS message_id, 1 AS phase, 0::bigint AS step_index,
           'search_knowledge_base' AS name,
           jsonb_build_object('query', turn.question)::text AS arguments,
           'Traccia ricostruita dalle citazioni salvate.' || E'\n\n'
               || retrieved.matches AS result
    FROM pg_temp.demo_turns AS turn
    JOIN retrieved ON retrieved.message_id = turn.assistant_id
    UNION ALL
    SELECT message_id, 2,
           row_number() OVER (PARTITION BY message_id ORDER BY document_name, page_number),
           'read_page', jsonb_build_object('page_id', page_id)::text,
           format('Estratti da %s, pagina %s:', document_name, page_number)
               || E'\n' || excerpts
    FROM pages
    UNION ALL
    SELECT turn.assistant_id, 3, 0::bigint, 'grade_retrieved_chunks',
           jsonb_build_object('question', turn.question, 'chunk_ids', retrieved.chunk_ids)::text,
           format('Selezione documentale: %s chunk in %s pagine.',
                  jsonb_array_length(retrieved.chunk_ids), retrieved.page_count)
               || E'\n' || checked.anchors
    FROM pg_temp.demo_turns AS turn
    JOIN retrieved ON retrieved.message_id = turn.assistant_id
    JOIN checked ON checked.message_id = turn.assistant_id
    UNION ALL
    SELECT retrieved.message_id, 4, 0::bigint, 'check_citation_integrity',
           jsonb_build_object('chunk_ids', retrieved.chunk_ids)::text,
           format('Integrità delle citazioni confermata: %s/%s passaggi trovati nelle pagine attese.',
                  checked.anchor_count, jsonb_array_length(turn.evidence))
               || E'\n' || checked.anchors
    FROM retrieved
    JOIN checked USING (message_id)
    JOIN pg_temp.demo_turns AS turn ON turn.assistant_id = retrieved.message_id
    WHERE checked.anchor_count = jsonb_array_length(turn.evidence)
)
INSERT INTO public.conversation_message_tool_traces (message_id, steps)
SELECT message_id, jsonb_agg(jsonb_build_object(
    'call_id', uuidv4(),
    'name', name,
    'arguments', arguments,
    'status', 'success',
    'result', result
) ORDER BY phase, step_index)
FROM steps
GROUP BY message_id;

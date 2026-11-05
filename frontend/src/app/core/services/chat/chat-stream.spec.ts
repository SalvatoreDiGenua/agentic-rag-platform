import { parseChatStreamEvent, readNdjsonLines } from './chat-stream';

describe('chat stream transport', () => {
  it('reads tool activity updates and rejects an invalid status', () => {
    const step = {
      call_id: 'call-1',
      name: 'search_knowledge_base',
      arguments: '{"query":"preavviso"}',
      status: 'success',
      result: 'Un risultato',
    };

    expect(
      parseChatStreamEvent(JSON.stringify({ type: 'tool_activity', step })),
    ).toEqual({ type: 'tool_activity', step });
    expect(
      parseChatStreamEvent(
        JSON.stringify({
          type: 'tool_activity',
          step: { ...step, status: 'unknown' },
        }),
      ),
    ).toBeNull();
  });

  it('handles NDJSON across arbitrary byte boundaries', async () => {
    const text =
      '{"type":"content","delta":"ciao"}\n{"type":"done","conversation_id":"id","verification_status":"verified","agent_type":"langgraph"}\n';
    const bytes = new TextEncoder().encode(text);
    const body = new ReadableStream<Uint8Array>({
      start(controller) {
        controller.enqueue(bytes.slice(0, 15));
        controller.enqueue(bytes.slice(15, 49));
        controller.enqueue(bytes.slice(49));
        controller.close();
      },
    });
    const lines: string[] = [];
    for await (const line of readNdjsonLines(body)) lines.push(line);
    expect(lines).toHaveLength(2);
    expect(parseChatStreamEvent(lines[0])).toEqual({
      type: 'content',
      delta: 'ciao',
    });
    expect(parseChatStreamEvent(lines[1])).toEqual({
      type: 'done',
      conversation_id: 'id',
      verification_status: 'verified',
      agent_type: 'langgraph',
    });
  });
  it('ignores malformed events, never treating them as trusted citations', () => {
    expect(parseChatStreamEvent('not-json')).toBeNull();
    expect(
      parseChatStreamEvent(
        '{"type":"citations","references":[{"document_id":2}]}',
      ),
    ).toEqual({ type: 'citations', references: [] });
  });

  it('decodes UTF-8 split across packets and a final line without newline', async () => {
    const text =
      '{"type":"content","delta":"caffè ☕"}\r\n' +
      '{"type":"error","message":"Errore"}';
    const bytes = new TextEncoder().encode(text);
    const cut = bytes.indexOf(0xc3) + 1;
    const body = new ReadableStream<Uint8Array>({
      start(controller) {
        controller.enqueue(bytes.slice(0, cut));
        controller.enqueue(bytes.slice(cut));
        controller.close();
      },
    });

    const lines: string[] = [];
    for await (const line of readNdjsonLines(body)) lines.push(line);

    expect(lines.map(parseChatStreamEvent)).toEqual([
      { type: 'content', delta: 'caffè ☕' },
      { type: 'error', message: 'Errore' },
    ]);
  });

  it('ignores malformed PDF bounding boxes and invalid page numbers', () => {
    const valid = {
      document_id: 'documento',
      filename: 'manuale.pdf',
      page_number: 1,
      text_quote: 'testo verificato',
      bounding_regions: [{ page_number: 1, rects_in: [[1, 2, 3, 4]] }],
    };
    const malformed = {
      ...valid,
      bounding_regions: [{ page_number: 1, rects_in: [['NaN', 2, 3, 4]] }],
    };
    const negativePage = { ...valid, page_number: -1 };
    const event = JSON.stringify({
      type: 'citations',
      references: [malformed, negativePage, valid],
    });

    expect(parseChatStreamEvent(event)).toEqual({
      type: 'citations',
      references: [valid],
    });
  });
});

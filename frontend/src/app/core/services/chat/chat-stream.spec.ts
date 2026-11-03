import { parseChatStreamEvent, readNdjsonLines } from './chat-stream';

describe('chat stream transport', () => {
  it('handles NDJSON across arbitrary byte boundaries', async () => {
    const text =
      '{"type":"content","delta":"ciao"}\n{"type":"done","conversation_id":"id","verification_status":"verified"}\n';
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
});

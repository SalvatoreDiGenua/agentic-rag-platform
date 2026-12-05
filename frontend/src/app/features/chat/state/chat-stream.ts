import { inject, Service } from '@angular/core';
import {
  AgentToolStep,
  AgentType,
  Configuration,
  StreamMessageRequest,
} from '../../../api';
import { Auth } from '../../../core/auth/auth';
import { ApiHttpError } from '../../../core/services/api-error/api-http-error';
import { ChatCitation, ChatStreamEvent } from '../../../core/models/chat';
import { TranslocoService } from '@jsverse/transloco';

@Service()
export class ChatStreamService {
  private readonly configuration = inject(Configuration);
  private readonly auth = inject(Auth);
  private readonly transloco = inject(TranslocoService);

  async *streamChat(
    conversationId: string,
    query: string,
    signal: AbortSignal,
  ): AsyncGenerator<ChatStreamEvent> {
    let response: Response;
    try {
      // Il client OpenAPI accumula la risposta; fetch consente di leggere
      // gli eventi NDJSON man mano e di interrompere la richiesta.
      const payload: StreamMessageRequest = { query };
      response = await fetch(
        `${this.configuration.basePath}/conversations/${encodeURIComponent(conversationId)}/messages/stream`,
        {
          method: 'POST',
          headers: {
            'Content-Type': 'application/json',
            Accept: 'application/x-ndjson',
          },
          credentials: 'include',
          body: JSON.stringify(payload),
          signal,
        },
      );
    } catch (error: unknown) {
      if (isAbortError(error)) throw error;
      throw new ApiHttpError(
        0,
        error instanceof Error
          ? error.message
          : this.transloco.translate('common.connectionError'),
      );
    }
    if (!response.ok) {
      if (response.status === 401) this.auth.expire();
      throw new ApiHttpError(response.status, `HTTP ${response.status}`);
    }
    if (!response.body)
      throw new Error(this.transloco.translate('common.streamError'));

    for await (const line of readNdjsonLines(response.body)) {
      const event = parseChatStreamEvent(line);
      if (event) yield event;
    }
  }
}

export async function* readNdjsonLines(
  body: ReadableStream<Uint8Array>,
): AsyncGenerator<string> {
  const reader = body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';
  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      const lines = buffer.split('\n');
      buffer = lines.pop() ?? '';
      for (const line of lines) if (line.trim()) yield line.trim();
    }
    buffer += decoder.decode();
    if (buffer.trim()) yield buffer.trim();
  } finally {
    await reader.cancel().catch(() => undefined);
    reader.releaseLock();
  }
}

export function parseChatStreamEvent(line: string): ChatStreamEvent | null {
  let value: unknown;
  try {
    value = JSON.parse(line);
  } catch {
    return null;
  }
  if (!value || typeof value !== 'object' || Array.isArray(value)) return null;
  const record = value as Record<string, unknown>;
  if (record['type'] === 'content' && typeof record['delta'] === 'string')
    return { type: 'content', delta: record['delta'] };
  if (record['type'] === 'error' && typeof record['message'] === 'string')
    return { type: 'error', message: record['message'] };
  if (record['type'] === 'tool_activity' && isAgentToolStep(record['step']))
    return { type: 'tool_activity', step: record['step'] };
  if (
    record['type'] === 'done' &&
    typeof record['conversation_id'] === 'string' &&
    typeof record['verification_status'] === 'string'
  ) {
    const agentType = record['agent_type'];
    return {
      type: 'done',
      conversation_id: record['conversation_id'],
      verification_status: record['verification_status'],
      ...((agentType === AgentType.Langchain ||
        agentType === AgentType.Langgraph) && {
        agent_type: agentType,
      }),
      ...(typeof record['user_message_id'] === 'string' && {
        user_message_id: record['user_message_id'],
      }),
      ...(typeof record['assistant_message_id'] === 'string' && {
        assistant_message_id: record['assistant_message_id'],
      }),
      ...(typeof record['assistant_created_at'] === 'string' && {
        assistant_created_at: record['assistant_created_at'],
      }),
    };
  }
  if (record['type'] === 'citations' && Array.isArray(record['references'])) {
    const references = record['references'].filter(isChatCitation);
    return { type: 'citations', references };
  }
  return null;
}

function isAgentToolStep(value: unknown): value is AgentToolStep {
  if (!value || typeof value !== 'object' || Array.isArray(value)) return false;
  const step = value as Record<string, unknown>;
  return (
    typeof step['call_id'] === 'string' &&
    typeof step['name'] === 'string' &&
    typeof step['arguments'] === 'string' &&
    (step['status'] === 'running' ||
      step['status'] === 'success' ||
      step['status'] === 'error') &&
    (step['result'] === null || typeof step['result'] === 'string')
  );
}

function isChatCitation(value: unknown): value is ChatCitation {
  if (!value || typeof value !== 'object' || Array.isArray(value)) return false;
  const r = value as Record<string, unknown>;
  return (
    typeof r['document_id'] === 'string' &&
    typeof r['filename'] === 'string' &&
    typeof r['page_number'] === 'number' &&
    Number.isInteger(r['page_number']) &&
    r['page_number'] > 0 &&
    typeof r['text_quote'] === 'string' &&
    Array.isArray(r['bounding_regions']) &&
    r['bounding_regions'].every(isBoundingRegion)
  );
}

function isBoundingRegion(value: unknown): boolean {
  if (!value || typeof value !== 'object' || Array.isArray(value)) return false;
  const region = value as Record<string, unknown>;
  const page = region['page_number'];
  const rects = region['rects_in'];

  return (
    typeof page === 'number' &&
    Number.isInteger(page) &&
    page > 0 &&
    Array.isArray(rects) &&
    rects.every(
      (rect: unknown) =>
        Array.isArray(rect) &&
        rect.length === 4 &&
        rect.every(
          (coordinate: unknown) =>
            typeof coordinate === 'number' && Number.isFinite(coordinate),
        ),
    )
  );
}

function isAbortError(error: unknown): boolean {
  return error instanceof DOMException && error.name === 'AbortError';
}

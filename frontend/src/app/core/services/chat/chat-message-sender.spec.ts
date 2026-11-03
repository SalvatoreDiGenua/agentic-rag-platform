import { TestBed } from '@angular/core/testing';
import { of, throwError } from 'rxjs';
import { vi } from 'vitest';
import { Router } from '@angular/router';
import { ConversationsService } from '../../../api';
import { ChatStreamService } from './chat-stream';
import { ChatMessageSender } from './chat-message-sender';
import { ChatHistoryStore } from '../../../shared/services/chat-history-store';
import { SnackbarService } from '../../../shared/services/snackbar';
import { ChatStreamEvent } from '../../models/chat';

describe('ChatMessageSender: sequential follow-up messages', () => {
  const history = { refresh: vi.fn() };
  const snackbar = { error: vi.fn(), warning: vi.fn() };
  const router = { navigate: vi.fn(async () => true) };
  const createConversation = vi.fn();
  const streams: string[] = [];
  let releaseFirst: (() => void) | undefined;
  let firstGate: Promise<void>;
  let sender: ChatMessageSender;

  beforeEach(() => {
    streams.length = 0;
    vi.clearAllMocks();
    firstGate = new Promise<void>((resolve) => { releaseFirst = resolve; });
    createConversation.mockReturnValue(of({ id: 'chat-new' }));

    const streamChat = vi.fn(async function* (
      _chatId: string,
      content: string,
      signal: AbortSignal,
    ): AsyncGenerator<ChatStreamEvent> {
      streams.push(content);
      if (content === 'prima') {
        await firstGate;
        if (signal.aborted) throw new DOMException('Aborted', 'AbortError');
      }
      yield { type: 'content', delta: 'Risposta: ' + content };
      yield { type: 'done', conversation_id: _chatId, verification_status: 'verified' };
    });

    TestBed.configureTestingModule({
      providers: [
        ChatMessageSender,
        { provide: ChatStreamService, useValue: { streamChat } },
        { provide: ConversationsService, useValue: {
          createConversationConversationsPost: createConversation,
        } },
        { provide: ChatHistoryStore, useValue: history },
        { provide: SnackbarService, useValue: snackbar },
        { provide: Router, useValue: router },
      ],
    });
    sender = TestBed.inject(ChatMessageSender);
  });

  afterEach(() => {
    releaseFirst?.();
  });

  it('accepts a second message while waiting but invokes the backend sequentially', async () => {
    const first = sender.send('prima', 'chat-1');
    const second = sender.send('seconda', 'chat-1');

    expect(sender.sending()).toBe(true);
    expect(sender.queuedCount()).toBe(1);
    expect(streams).toEqual(['prima']);
    expect(sender.messages().map((message) => message.content))
      .toEqual(['prima', '', 'seconda', '']);
    expect(sender.messages()[3].status).toBe('queued');

    releaseFirst?.();
    await Promise.all([first, second]);

    expect(streams).toEqual(['prima', 'seconda']);
    expect(sender.messages().map((message) => message.content))
      .toEqual(['prima', 'Risposta: prima', 'seconda', 'Risposta: seconda']);
    expect(sender.messages().filter((message) => message.status === 'complete')).toHaveLength(4);
    expect(sender.queuedCount()).toBe(0);
    expect(sender.sending()).toBe(false);
    expect(history.refresh).toHaveBeenCalledTimes(2);
  });

  it('creates a new conversation once even if another message is queued immediately', async () => {
    const first = sender.send('prima', undefined);
    const second = sender.send('seconda', undefined);
    await Promise.resolve();
    await Promise.resolve();

    expect(createConversation).toHaveBeenCalledTimes(1);
    expect(router.navigate).toHaveBeenCalledWith(['/shell/chat'], {
      queryParams: { chat_id: 'chat-new' },
    });

    releaseFirst?.();
    await Promise.all([first, second]);

    expect(streams).toEqual(['prima', 'seconda']);
    expect(sender.chatId()).toBe('chat-new');
  });

  it('does not mix two conversations while a turn is being processed', async () => {
    const first = sender.send('prima', 'chat-1');
    await sender.send('domanda per altra chat', 'chat-2');

    expect(sender.messages()).toHaveLength(2);
    expect(snackbar.warning).toHaveBeenCalledOnce();
    releaseFirst?.();
    await first;
    expect(streams).toEqual(['prima']);
  });

  it('stops the active request and marks queued messages as cancelled', async () => {
    const first = sender.send('prima', 'chat-1');
    const second = sender.send('seconda', 'chat-1');
    sender.cancel();
    releaseFirst?.();

    await Promise.all([first, second]);

    expect(streams).toEqual(['prima']);
    expect(sender.sending()).toBe(false);
    expect(sender.messages()[1].status).toBe('error');
    expect(sender.messages()[3].status).toBe('error');
    expect(sender.queuedCount()).toBe(0);
  });

  it('shows an error and resolves queued turns if creating a conversation fails', async () => {
    createConversation.mockReturnValue(
      throwError(() => new Error('Backend unavailable')),
    );

    const first = sender.send('una domanda', undefined);
    const second = sender.send('una seconda domanda', undefined);
    await Promise.all([first, second]);

    expect(streams).toEqual([]);
    expect(sender.messages()).toHaveLength(4);
    expect(sender.messages()[1].status).toBe('error');
    expect(sender.messages()[3].status).toBe('error');
    expect(sender.sending()).toBe(false);
    expect(sender.queuedCount()).toBe(0);
    expect(snackbar.error).toHaveBeenCalledOnce();
  });

});

import { TestBed } from '@angular/core/testing';
import { of, Subject, throwError } from 'rxjs';
import { vi } from 'vitest';
import { Router } from '@angular/router';
import { ConversationsService } from '../../../api';
import { ChatStreamService } from './chat-stream';
import { ChatMessageSender } from './chat-message-sender';
import { ChatHistoryStore } from '../../../shared/services/chat-history-store';
import { SnackbarService } from '../../../shared/services/snackbar';
import { ChatStreamEvent } from '../../models/chat';

describe('ChatMessageSender: independent conversations', () => {
  const history = { refresh: vi.fn() };
  const snackbar = { error: vi.fn(), warning: vi.fn() };
  const router = {
    url: '/shell/chat?chat_id=chat-1',
    navigate: vi.fn(async () => true),
    parseUrl: vi.fn((url: string) => ({
      queryParams: {
        chat_id: new URL(url, 'http://localhost').searchParams.get('chat_id'),
        collection_id: new URL(url, 'http://localhost').searchParams.get(
          'collection_id',
        ),
      },
    })),
  };
  const createConversation = vi.fn();
  const streams: string[] = [];
  let releaseFirst: (() => void) | undefined;
  let firstGate: Promise<void>;
  let sender: ChatMessageSender;

  beforeEach(() => {
    streams.length = 0;
    vi.clearAllMocks();
    router.url = '/shell/chat?chat_id=chat-1';
    firstGate = new Promise<void>((resolve) => {
      releaseFirst = resolve;
    });
    createConversation.mockReturnValue(of({ id: 'chat-new' }));

    const streamChat = vi.fn(async function* (
      chatId: string,
      content: string,
      signal: AbortSignal,
    ): AsyncGenerator<ChatStreamEvent> {
      streams.push(chatId + ':' + content);
      if (content === 'prima') {
        await firstGate;
        if (signal.aborted) throw new DOMException('Aborted', 'AbortError');
      }
      yield { type: 'content', delta: 'Risposta: ' + content };
      yield {
        type: 'done',
        conversation_id: chatId,
        verification_status:
          content === 'seconda' ? 'grounding_failed' : 'verified',
      };
    });

    TestBed.configureTestingModule({
      providers: [
        ChatMessageSender,
        { provide: ChatStreamService, useValue: { streamChat } },
        {
          provide: ConversationsService,
          useValue: {
            createConversationConversationsPost: createConversation,
          },
        },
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

  it('queues multiple turns in the same conversation and sends them sequentially', async () => {
    const first = sender.send('prima', 'chat-1');
    const second = sender.send('seconda', 'chat-1');

    expect(sender.isSending('chat-1')).toBe(true);
    expect(sender.queuedCountFor('chat-1')).toBe(1);
    expect(streams).toEqual(['chat-1:prima']);
    expect(
      sender.messagesFor('chat-1').map((message) => message.content),
    ).toEqual(['prima', '', 'seconda', '']);
    expect(sender.messagesFor('chat-1')[3].status).toBe('queued');

    releaseFirst?.();
    await Promise.all([first, second]);

    expect(streams).toEqual(['chat-1:prima', 'chat-1:seconda']);
    expect(
      sender.messagesFor('chat-1').map((message) => message.content),
    ).toEqual(['prima', 'Risposta: prima', 'seconda', 'Risposta: seconda']);
    expect(sender.messagesFor('chat-1')[3].verificationStatus).toBe(
      'grounding_failed',
    );
    expect(
      sender
        .messagesFor('chat-1')
        .filter((message) => message.status === 'complete'),
    ).toHaveLength(4);
    expect(sender.queuedCountFor('chat-1')).toBe(0);
    expect(sender.isSending('chat-1')).toBe(false);
    expect(history.refresh).toHaveBeenCalledTimes(2);
  });

  it('can open a blank New chat while another conversation is processing', async () => {
    const first = sender.send('prima', 'chat-1');

    expect(sender.isSending('chat-1')).toBe(true);
    expect(sender.isSending(undefined)).toBe(false);
    expect(sender.messagesFor(undefined)).toEqual([]);
    expect(sender.queuedCountFor(undefined)).toBe(0);

    // The page is now /shell/chat without the old chat_id query param.
    router.url = '/shell/chat';
    const second = sender.send('seconda', undefined);
    await Promise.resolve();
    await Promise.resolve();

    expect(createConversation).toHaveBeenCalledOnce();
    expect(router.navigate).toHaveBeenCalledWith(['/shell/chat'], {
      queryParams: { chat_id: 'chat-new' },
    });
    // The second conversation must finish *before* the first one is released:
    // they are independent, but completion is still asynchronous.
    await second;
    expect(streams).toContain('chat-new:seconda');
    expect(sender.isSending('chat-1')).toBe(true);
    expect(sender.messagesFor('chat-1')[1].status).toBe('streaming');
    expect(
      sender.messagesFor('chat-new').map((message) => message.content),
    ).toEqual(['seconda', 'Risposta: seconda']);
    expect(sender.messagesFor(undefined)).toEqual([]);

    releaseFirst?.();
    await Promise.all([first, second]);
    expect(sender.messagesFor('chat-1')[1].content).toBe('Risposta: prima');
  });

  it('does not navigate away when a new chat is created after the user switched tabs', async () => {
    router.url = '/shell/chat';
    const deferred = new Subject<{ id: string }>();
    createConversation.mockReturnValue(deferred);
    const pending = sender.send('seconda', undefined);
    router.url = '/shell/chat?chat_id=chat-other';

    deferred.next({ id: 'chat-new' });
    deferred.complete();
    await pending;

    expect(router.navigate).not.toHaveBeenCalled();
    expect(sender.messagesFor('chat-new')[1].status).toBe('complete');
    expect(sender.messagesFor(undefined)).toEqual([]);
  });

  it('stops only the active conversation and leaves background work running', async () => {
    const first = sender.send('prima', 'chat-1');
    const second = sender.send('seconda', 'chat-2');
    await second;

    sender.cancel('chat-2');
    expect(sender.isSending('chat-1')).toBe(true);
    expect(sender.isSending('chat-2')).toBe(false);
    releaseFirst?.();
    await first;
    expect(sender.messagesFor('chat-1')[1].status).toBe('complete');
  });

  it('cancels an active stream and queued turns in that conversation', async () => {
    const first = sender.send('prima', 'chat-1');
    const second = sender.send('seconda', 'chat-1');
    sender.cancel('chat-1');
    releaseFirst?.();

    await Promise.all([first, second]);
    expect(streams).toEqual(['chat-1:prima']);
    expect(sender.isSending('chat-1')).toBe(false);
    expect(sender.messagesFor('chat-1')[1].status).toBe('error');
    expect(sender.messagesFor('chat-1')[3].status).toBe('error');
    expect(sender.queuedCountFor('chat-1')).toBe(0);
  });

  it('creates the conversation only once for queued messages in a new chat', async () => {
    router.url = '/shell/chat';
    const first = sender.send('prima', undefined);
    const second = sender.send('seconda', undefined);
    await Promise.resolve();
    await Promise.resolve();

    expect(createConversation).toHaveBeenCalledOnce();
    releaseFirst?.();
    await Promise.all([first, second]);
    expect(streams).toEqual(['chat-new:prima', 'chat-new:seconda']);
    expect(sender.messagesFor('chat-new')).toHaveLength(4);
  });

  it('captures collection scope and keeps simultaneous new drafts separate', async () => {
    router.url = '/shell/chat?collection_id=collection-A';
    const firstCreate = new Subject<{ id: string }>();
    const secondCreate = new Subject<{ id: string }>();
    createConversation.mockImplementation((collectionId: string) =>
      collectionId === 'collection-A' ? firstCreate : secondCreate,
    );
    const first = sender.send('question A', undefined, 'collection-A');
    router.url = '/shell/chat?collection_id=collection-B';
    const second = sender.send('question B', undefined, 'collection-B');
    expect(createConversation.mock.calls).toEqual([
      ['collection-A'],
      ['collection-B'],
    ]);
    expect(sender.messagesFor(undefined, 'collection-A')[0].content).toBe(
      'question A',
    );
    expect(sender.messagesFor(undefined, 'collection-B')[0].content).toBe(
      'question B',
    );
    firstCreate.next({ id: 'chat-A' });
    firstCreate.complete();
    await first;
    expect(router.navigate).not.toHaveBeenCalled();
    secondCreate.next({ id: 'chat-B' });
    secondCreate.complete();
    await second;
    expect(router.navigate).toHaveBeenCalledWith(['/shell/chat'], {
      queryParams: { chat_id: 'chat-B', collection_id: 'collection-B' },
    });
    expect(streams).toEqual(['chat-A:question A', 'chat-B:question B']);
  });

  it('marks queued messages with an error if conversation creation fails', async () => {
    createConversation.mockReturnValue(
      throwError(() => new Error('Backend unavailable')),
    );

    const first = sender.send('una domanda', undefined);
    const second = sender.send('una seconda domanda', undefined);
    await Promise.all([first, second]);

    expect(streams).toEqual([]);
    expect(sender.messagesFor(undefined)).toHaveLength(4);
    expect(sender.messagesFor(undefined)[1].status).toBe('error');
    expect(sender.messagesFor(undefined)[3].status).toBe('error');
    expect(sender.isSending(undefined)).toBe(false);
    expect(sender.queuedCountFor(undefined)).toBe(0);
    expect(snackbar.error).toHaveBeenCalledOnce();
  });
});

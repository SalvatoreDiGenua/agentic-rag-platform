import { TestBed } from '@angular/core/testing';
import { of, Subject, throwError } from 'rxjs';
import { vi } from 'vitest';
import { Router } from '@angular/router';
import {
  ConversationsService,
  StartConversationResult,
  StartConversationResultStatusEnum,
  StartConversationResultModeEnum,
} from '../../../api';
import { ChatStreamService } from './chat-stream';
import { ChatMessageSender } from './chat-message-sender';
import { ChatHistoryStore } from '../../../shared/services/chat-history-store';
import { SnackbarService } from '../../../shared/services/snackbar';
import { ChatStreamEvent } from '../../../core/models/chat';
import { TranslocoTestingModule } from '@jsverse/transloco';
import { italianTestTranslations } from '../../../testing/transloco-test';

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
        scope: new URL(url, 'http://localhost').searchParams.get('scope'),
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
    createConversation.mockReturnValue(of(selected('chat-new')));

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
      imports: [
        TranslocoTestingModule.forRoot({
          langs: { it: italianTestTranslations },
          translocoConfig: { defaultLang: 'it', availableLangs: ['it'] },
          preloadLangs: true,
        }),
      ],
      providers: [
        ChatMessageSender,
        { provide: ChatStreamService, useValue: { streamChat } },
        {
          provide: ConversationsService,
          useValue: {
            startConversationConversationsStartPost: createConversation,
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

  it('retries unavailable startup with the exact queued question once despite repeated clicks', async () => {
    const retryResult = new Subject<StartConversationResult>();
    createConversation
      .mockReturnValueOnce(throwError(() => new Error('offline')))
      .mockReturnValueOnce(retryResult);
    const pending = sender.send('La stessa domanda?', undefined);
    await Promise.resolve();
    await Promise.resolve();
    sender.retryRouting(undefined, 'automatic');
    sender.retryRouting(undefined, 'automatic');
    expect(createConversation).toHaveBeenCalledTimes(2);
    expect(createConversation.mock.calls[1][0]).toEqual({
      query: 'La stessa domanda?',
      mode: 'automatic',
      collection_id: null,
    });
    retryResult.next(selected('chat-retried'));
    retryResult.complete();
    await pending;
    expect(streams).toEqual(['chat-retried:La stessa domanda?']);
    expect(sender.messagesFor('chat-retried')).toHaveLength(2);
  });

  it('retains the draft after retry fails and cancellation suppresses a late retry result', async () => {
    const late = new Subject<StartConversationResult>();
    createConversation
      .mockReturnValueOnce(throwError(() => new Error('offline')))
      .mockReturnValueOnce(throwError(() => new Error('still offline')))
      .mockReturnValueOnce(late);
    const pending = sender.send('Keep me', undefined);
    await Promise.resolve();
    await Promise.resolve();
    sender.retryRouting(undefined, 'automatic');
    await Promise.resolve();
    await Promise.resolve();
    expect(sender.routingFor(undefined)?.status).toBe('unavailable');
    expect(sender.queuedCountFor(undefined)).toBe(1);
    sender.retryRouting(undefined, 'automatic');
    sender.cancel(undefined);
    late.next(selected('late-chat'));
    late.complete();
    await pending;
    await Promise.resolve();
    expect(streams).toEqual([]);
    expect(sender.routingFor(undefined)).toBeNull();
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
    const deferred = new Subject<StartConversationResult>();
    createConversation.mockReturnValue(deferred);
    const pending = sender.send('seconda', undefined);
    router.url = '/shell/chat?chat_id=chat-other';

    deferred.next(selected('chat-new'));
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
    const firstCreate = new Subject<StartConversationResult>();
    const secondCreate = new Subject<StartConversationResult>();
    createConversation.mockImplementation(
      (request: { collection_id: string }) =>
        request.collection_id === 'collection-A' ? firstCreate : secondCreate,
    );
    const first = sender.send('question A', undefined, 'collection-A');
    router.url = '/shell/chat?collection_id=collection-B';
    const second = sender.send('question B', undefined, 'collection-B');
    expect(createConversation.mock.calls).toEqual([
      [{ query: 'question A', mode: 'manual', collection_id: 'collection-A' }],
      [{ query: 'question B', mode: 'manual', collection_id: 'collection-B' }],
    ]);
    expect(sender.messagesFor(undefined, 'collection-A')[0].content).toBe(
      'question A',
    );
    expect(sender.messagesFor(undefined, 'collection-B')[0].content).toBe(
      'question B',
    );
    firstCreate.next(selected('chat-A', 'collection-A'));
    firstCreate.complete();
    await first;
    expect(router.navigate).not.toHaveBeenCalled();
    secondCreate.next(selected('chat-B', 'collection-B'));
    secondCreate.complete();
    await second;
    expect(router.navigate).toHaveBeenCalledWith(['/shell/chat'], {
      queryParams: { chat_id: 'chat-B' },
    });
    expect(streams).toEqual(['chat-A:question A', 'chat-B:question B']);
  });

  it('retains first turns for manual recovery when conversation startup fails', async () => {
    createConversation.mockReturnValue(
      throwError(() => new Error('Backend unavailable')),
    );

    const first = sender.send('una domanda', undefined);
    const second = sender.send('una seconda domanda', undefined);
    await Promise.resolve();
    await Promise.resolve();
    expect(sender.routingFor(undefined)?.status).toBe('unavailable');
    sender.cancel(undefined);
    await Promise.all([first, second]);

    expect(streams).toEqual([]);
    expect(sender.messagesFor(undefined)).toHaveLength(4);
    expect(sender.messagesFor(undefined)[1].status).toBe('error');
    expect(sender.messagesFor(undefined)[3].status).toBe('error');
    expect(sender.isSending(undefined)).toBe(false);
    expect(sender.queuedCountFor(undefined)).toBe(0);
    expect(snackbar.error).not.toHaveBeenCalled();
  });
  it.each([
    StartConversationResultStatusEnum.Ambiguous,
    StartConversationResultStatusEnum.NoMatch,
    StartConversationResultStatusEnum.Unavailable,
  ])(
    'keeps the first question pending on %s and sends it once after a manual choice',
    async (status) => {
      router.url = '/shell/chat';
      createConversation.mockReturnValueOnce(
        of({
          status,
          conversation: null,
          candidates: [],
          reason: 'Choose',
          mode: 'automatic',
          model: null,
          elapsed_ms: 0,
        }),
      );
      const first = sender.send('first question', undefined);
      const second = sender.send('follow-up', undefined);
      await Promise.resolve();
      await Promise.resolve();
      expect(streams).toEqual([]);
      expect(sender.routingFor(undefined)?.status).toBe(status);
      expect(sender.isSending(undefined)).toBe(false);
      expect(sender.queuedCountFor(undefined)).toBe(2);
      createConversation.mockReturnValue(
        of(selected('resolved', 'collection-A')),
      );
      sender.resolveRouting('collection-A');
      sender.resolveRouting('collection-A');
      await Promise.all([first, second]);
      expect(createConversation).toHaveBeenNthCalledWith(1, {
        query: 'first question',
        mode: 'automatic',
        collection_id: null,
      });
      expect(createConversation).toHaveBeenNthCalledWith(2, {
        query: 'first question',
        mode: 'manual',
        collection_id: 'collection-A',
      });
      expect(streams).toEqual([
        'resolved:first question',
        'resolved:follow-up',
      ]);
    },
  );

  it('keeps automatic and explicit independent drafts separate and does not navigate for a stale scope', async () => {
    const automatic = new Subject<StartConversationResult>();
    const independent = new Subject<StartConversationResult>();
    createConversation.mockImplementation((request: { mode: string }) =>
      request.mode === 'automatic' ? automatic : independent,
    );
    router.url = '/shell/chat';
    const first = sender.send('auto', undefined);
    router.url = '/shell/chat?scope=independent';
    const second = sender.send('independent', undefined, undefined, 'manual');
    expect(sender.messagesFor(undefined)[0].content).toBe('auto');
    expect(sender.messagesFor(undefined, undefined, 'manual')[0].content).toBe(
      'independent',
    );
    automatic.next(selected('automatic-chat'));
    automatic.complete();
    await first;
    expect(router.navigate).not.toHaveBeenCalled();
    independent.next(selected('independent-chat'));
    independent.complete();
    await second;
    expect(router.navigate).toHaveBeenCalledWith(['/shell/chat'], {
      queryParams: { chat_id: 'independent-chat' },
    });
  });

  it('does not stream or navigate when cancelled during automatic routing', async () => {
    router.url = '/shell/chat';
    const deferred = new Subject<StartConversationResult>();
    createConversation.mockReturnValue(deferred);
    const first = sender.send('cancelled', undefined);
    sender.cancel(undefined);
    deferred.next(selected('orphan'));
    deferred.complete();
    await first;
    await Promise.resolve();
    expect(streams).toEqual([]);
    expect(router.navigate).not.toHaveBeenCalled();
    expect(sender.messagesFor(undefined)[1].status).toBe('error');
  });

  it('keeps a fresh question when an older cancelled startup finishes later', async () => {
    router.url = '/shell/chat';
    const stale = new Subject<StartConversationResult>();
    const fresh = new Subject<StartConversationResult>();
    createConversation.mockReturnValueOnce(stale).mockReturnValueOnce(fresh);
    const first = sender.send('old question', undefined);
    sender.cancel(undefined);
    expect(sender.isSending(undefined)).toBe(false);
    const second = sender.send('new question', undefined);
    stale.next(selected('stale'));
    stale.complete();
    await first;
    await Promise.resolve();
    expect(sender.messagesFor(undefined)[0].content).toBe('new question');
    expect(sender.isSending(undefined)).toBe(true);
    fresh.next(selected('fresh'));
    fresh.complete();
    await second;
    expect(streams).toEqual(['fresh:new question']);
  });

  it('returns to automatic after cancelling a failed manual recovery', async () => {
    router.url = '/shell/chat';
    createConversation.mockReturnValueOnce(
      of({
        status: StartConversationResultStatusEnum.Ambiguous,
        reason: 'Choose',
        mode: StartConversationResultModeEnum.Automatic,
        elapsed_ms: 0,
      }),
    );
    const first = sender.send('old question', undefined);
    await Promise.resolve();
    createConversation.mockReturnValueOnce(
      throwError(() => new Error('Collection deleted')),
    );
    sender.resolveRouting('deleted');
    await Promise.resolve();
    expect(sender.routingFor(undefined)?.status).toBe('unavailable');
    sender.cancel(undefined);
    await first;
    createConversation.mockReturnValueOnce(of(selected('fresh')));
    await sender.send('new question', undefined);
    expect(createConversation).toHaveBeenLastCalledWith({
      query: 'new question',
      mode: 'automatic',
      collection_id: null,
    });
    expect(streams).toEqual(['fresh:new question']);
  });
});

function selected(id: string, collectionId?: string): StartConversationResult {
  return {
    status: StartConversationResultStatusEnum.Selected,
    conversation: { id, created_at: '', collection_id: collectionId ?? null },
    candidates: [],
    reason: 'Selected',
    mode: StartConversationResultModeEnum.Automatic,
    model: null,
    elapsed_ms: 0,
  };
}

import { inject, Service, signal } from '@angular/core';
import { Router } from '@angular/router';
import { firstValueFrom } from 'rxjs';
import { ConversationsService } from '../../../api';
import { ChatCitation, ChatMessage } from '../../models/chat';
import { ChatStreamService } from './chat-stream';
import { ChatHistoryStore } from '../../../shared/services/chat-history-store';
import { getApiErrorMessage } from '../api-error/api-error-message';
import { SnackbarService } from '../../../shared/services/snackbar';

const NEW_CONVERSATION_KEY = '@new';

interface QueuedTurn {
  content: string;
  assistantId: string;
  resolve: () => void;
}

interface ConversationWorker {
  key: string;
  conversationId: string | undefined;
  messages: ChatMessage[];
  queue: QueuedTurn[];
  processing: boolean;
  cancelled: boolean;
  controller: AbortController | null;
}

interface ConversationSnapshot {
  messages: ChatMessage[];
  processing: boolean;
  queuedCount: number;
}

@Service()
export class ChatMessageSender {
  private readonly stream = inject(ChatStreamService);
  private readonly conversations = inject(ConversationsService);
  private readonly history = inject(ChatHistoryStore);
  private readonly router = inject(Router);
  private readonly snackbar = inject(SnackbarService);

  // Angular keeps the /shell/chat component alive when only chat_id changes.
  // Each conversation therefore needs its own worker and reactive state.
  private readonly workers = new Map<string, ConversationWorker>();
  private readonly snapshots = signal<Record<string, ConversationSnapshot>>({});

  messagesFor(chatId: string | undefined): ChatMessage[] {
    return this.snapshots()[this.keyFor(chatId)]?.messages ?? [];
  }

  isSending(chatId: string | undefined): boolean {
    return this.snapshots()[this.keyFor(chatId)]?.processing ?? false;
  }

  queuedCountFor(chatId: string | undefined): number {
    return this.snapshots()[this.keyFor(chatId)]?.queuedCount ?? 0;
  }

  /** Stop only the currently viewed conversation, never background chats. */
  cancel(chatId: string | undefined): void {
    const worker = this.workers.get(this.keyFor(chatId));
    if (!worker?.processing) return;

    worker.cancelled = true;
    worker.controller?.abort();
    this.failQueue(worker, 'Invio annullato.');
  }

  /**
   * Different conversations run independently, while turns in a given
   * conversation are serialized to preserve RAG history and grounding.
   */
  send(content: string, chatId: string | undefined): Promise<void> {
    const text = content.trim();
    if (!text) return Promise.resolve();

    const key = this.keyFor(chatId);
    let worker = this.workers.get(key);
    if (!worker) {
      worker = {
        key,
        conversationId: chatId,
        messages: [],
        queue: [],
        processing: false,
        cancelled: false,
        controller: null,
      };
      this.workers.set(key, worker);
    }

    const user = makeMessage('user', text, 'complete');
    const assistant = makeMessage('assistant', '', 'queued');
    worker.messages.push(user, assistant);

    return new Promise<void>((resolve) => {
      worker.queue.push({ content: text, assistantId: assistant.id, resolve });
      this.publish(worker);
      if (!worker.processing) void this.drainQueue(worker);
    });
  }

  private keyFor(chatId: string | undefined): string {
    return chatId ?? NEW_CONVERSATION_KEY;
  }

  private publish(worker: ConversationWorker): void {
    const snapshot: ConversationSnapshot = {
      messages: [...worker.messages],
      processing: worker.processing,
      queuedCount: worker.queue.length,
    };
    this.snapshots.update((current) => ({
      ...current,
      [worker.key]: snapshot,
    }));
  }

  /** Move the unsaved draft to its real ID without leaking it into "New chat". */
  private attachId(worker: ConversationWorker, id: string): void {
    const oldKey = worker.key;
    this.workers.delete(oldKey);
    worker.key = id;
    worker.conversationId = id;
    this.workers.set(id, worker);
    this.snapshots.update((current) => {
      const next = { ...current };
      delete next[oldKey];
      next[id] = {
        messages: [...worker.messages],
        processing: worker.processing,
        queuedCount: worker.queue.length,
      };
      return next;
    });
  }

  private async drainQueue(worker: ConversationWorker): Promise<void> {
    if (worker.processing) return;
    worker.processing = true;
    worker.cancelled = false;
    this.publish(worker);

    try {
      let id = worker.conversationId;

      if (!id) {
        try {
          const conversation = await firstValueFrom(
            this.conversations.createConversationConversationsPost(),
          );
          id = conversation.id;
          this.attachId(worker, id);

          if (worker.cancelled) return;

          // Do not steal focus if the user switched to an existing chat while
          // the POST /conversations request was being processed.
          const currentUrl = this.router.parseUrl(this.router.url);
          if (
            this.router.url.split('?')[0] === '/shell/chat' &&
            !currentUrl.queryParams['chat_id']
          ) {
            await this.router.navigate(['/shell/chat'], {
              queryParams: { chat_id: id },
            });
          }
          this.history.refresh();
        } catch (error: unknown) {
          if (!worker.cancelled) {
            const message = getApiErrorMessage(error);
            this.failQueue(worker, message);
            this.snackbar.error(message, 'Creazione conversazione fallita');
          }
          return;
        }
      }

      while (worker.queue.length && !worker.cancelled) {
        const turn = worker.queue.shift()!;
        const controller = new AbortController();
        worker.controller = controller;
        this.patch(worker, turn.assistantId, { status: 'streaming' });
        this.publish(worker);

        let assistantText = '';
        let citations: ChatCitation[] = [];
        let completed = false;

        try {
          for await (const event of this.stream.streamChat(
            id,
            turn.content,
            controller.signal,
          )) {
            if (event.type === 'content') {
              assistantText += event.delta;
              this.patch(worker, turn.assistantId, { content: assistantText });
            } else if (event.type === 'citations') {
              citations = event.references;
              this.patch(worker, turn.assistantId, { citations });
            } else if (event.type === 'error') {
              throw new Error(event.message);
            } else if (event.type === 'done') {
              completed = true;
            }
          }

          if (controller.signal.aborted) {
            this.patch(worker, turn.assistantId, {
              content: 'Risposta interrotta.',
              status: 'error',
            });
          } else if (!completed) {
            throw new Error('Stream terminato senza conferma.');
          } else {
            this.patch(worker, turn.assistantId, {
              content: assistantText,
              status: 'complete',
              citations,
            });
            this.history.refresh();
          }
        } catch (error: unknown) {
          if (controller.signal.aborted) {
            this.patch(worker, turn.assistantId, {
              content: 'Risposta interrotta.',
              status: 'error',
            });
          } else {
            const message = getApiErrorMessage(error);
            this.patch(worker, turn.assistantId, {
              content: assistantText || message,
              status: 'error',
            });
            this.snackbar.error(message, 'Invio messaggio fallito');
          }
        } finally {
          worker.controller = null;
          turn.resolve();
        }
      }
    } finally {
      if (worker.queue.length) this.failQueue(worker, 'Invio annullato.');
      worker.processing = false;
      worker.cancelled = false;
      this.publish(worker);
    }
  }

  private failQueue(worker: ConversationWorker, message: string): void {
    for (const item of worker.queue.splice(0)) {
      this.patch(worker, item.assistantId, {
        content: message,
        status: 'error',
      });
      item.resolve();
    }
    this.publish(worker);
  }

  private patch(
    worker: ConversationWorker,
    id: string,
    patch: Partial<ChatMessage>,
  ): void {
    worker.messages = worker.messages.map((message) =>
      message.id === id ? { ...message, ...patch } : message,
    );
    this.publish(worker);
  }
}

function makeMessage(
  role: ChatMessage['role'],
  content: string,
  status: ChatMessage['status'],
): ChatMessage {
  return {
    id: crypto.randomUUID(),
    role,
    content,
    status,
    time: new Date().toISOString(),
  };
}

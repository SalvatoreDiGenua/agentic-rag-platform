import { inject, Service, signal } from '@angular/core';
import { Router } from '@angular/router';
import { firstValueFrom } from 'rxjs';
import { AgentToolStep, ConversationsService } from '../../../api';
import { ChatCitation, ChatMessage, ChatStreamEvent } from '../../models/chat';
import { ChatStreamService } from './chat-stream';
import { ChatHistoryStore } from '../../../shared/services/chat-history-store';
import { getApiErrorMessage } from '../api-error/api-error-message';
import { SnackbarService } from '../../../shared/services/snackbar';

const NEW_CONVERSATION_KEY = '@new';

interface QueuedTurn {
  content: string;
  userId: string;
  assistantId: string;
  resolve: () => void;
}

interface ConversationWorker {
  key: string;
  conversationId: string | undefined;
  collectionId: string | undefined;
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

  // Angular riutilizza il componente quando cambia chat_id: ogni conversazione
  // mantiene una propria coda, senza bloccare i messaggi delle altre.
  private readonly workers = new Map<string, ConversationWorker>();
  private readonly snapshots = signal<Record<string, ConversationSnapshot>>({});

  messagesFor(
    chatId: string | undefined,
    collectionId?: string,
  ): ChatMessage[] {
    return this.snapshots()[this.keyFor(chatId, collectionId)]?.messages ?? [];
  }

  isSending(chatId: string | undefined, collectionId?: string): boolean {
    return (
      this.snapshots()[this.keyFor(chatId, collectionId)]?.processing ?? false
    );
  }

  queuedCountFor(chatId: string | undefined, collectionId?: string): number {
    return (
      this.snapshots()[this.keyFor(chatId, collectionId)]?.queuedCount ?? 0
    );
  }

  /** Interrompe solo la conversazione richiesta, non quelle in background. */
  cancel(chatId: string | undefined, collectionId?: string): void {
    const worker = this.workers.get(this.keyFor(chatId, collectionId));
    if (!worker?.processing) return;

    worker.cancelled = true;
    worker.controller?.abort();
    this.failQueue(worker, 'Invio annullato.');
  }

  /**
   * Le chat sono indipendenti; i turni della stessa chat sono serializzati
   * per preservare l'ordine della cronologia usata dal grounding RAG.
   */
  send(
    content: string,
    chatId: string | undefined,
    collectionId?: string,
  ): Promise<void> {
    const text = content.trim();
    if (!text) return Promise.resolve();

    const key = this.keyFor(chatId, collectionId);
    let worker = this.workers.get(key);
    if (!worker) {
      worker = {
        key,
        conversationId: chatId,
        collectionId,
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
      worker.queue.push({
        content: text,
        userId: user.id,
        assistantId: assistant.id,
        resolve,
      });
      this.publish(worker);
      if (!worker.processing) void this.drainQueue(worker);
    });
  }

  private keyFor(chatId: string | undefined, collectionId?: string): string {
    return chatId ?? `${NEW_CONVERSATION_KEY}:${collectionId ?? 'independent'}`;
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

  /** Associa la bozza al nuovo ID senza mostrarla più in "Nuova chat". */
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
            this.conversations.createConversationConversationsPost(
              worker.collectionId,
            ),
          );
          id = conversation.id;
          this.attachId(worker, id);

          if (worker.cancelled) return;

          // Non cambiare pagina se l'utente ha aperto un'altra chat durante
          // la creazione della nuova conversazione.
          const currentUrl = this.router.parseUrl(this.router.url);
          if (
            this.router.url.split('?')[0] === '/shell/chat' &&
            !currentUrl.queryParams['chat_id'] &&
            (currentUrl.queryParams['collection_id'] ?? undefined) ===
              worker.collectionId
          ) {
            await this.router.navigate(['/shell/chat'], {
              queryParams: {
                chat_id: id,
                ...(worker.collectionId
                  ? { collection_id: worker.collectionId }
                  : {}),
              },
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

        let assistantText = '';
        let citations: ChatCitation[] = [];
        const toolActivity = new Map<string, AgentToolStep>();
        let completion: Extract<ChatStreamEvent, { type: 'done' }> | undefined;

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
            } else if (event.type === 'tool_activity') {
              toolActivity.set(event.step.call_id, event.step);
              this.patch(worker, turn.assistantId, {
                toolActivity: [...toolActivity.values()],
              });
            } else if (event.type === 'error') {
              throw new Error(event.message);
            } else if (event.type === 'done') {
              completion = event;
              this.patch(worker, turn.userId, {
                persistedId: event.user_message_id,
              });
            }
          }

          // Il backend deve confermare la fine: un'interruzione non è un successo.
          if (controller.signal.aborted) throw new Error('Invio annullato.');
          if (!completion) {
            throw new Error('Stream terminato senza conferma.');
          }

          this.patch(worker, turn.assistantId, {
            content: assistantText,
            status: 'complete',
            time: completion.assistant_created_at ?? new Date().toISOString(),
            citations,
            persistedId: completion.assistant_message_id,
            verificationStatus: completion.verification_status,
            agentType: completion.agent_type,
          });
          this.history.refresh();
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

import { inject, Service, signal } from '@angular/core';
import { Router } from '@angular/router';
import { firstValueFrom } from 'rxjs';
import { ConversationsService } from '../../../api';
import { ChatCitation, ChatMessage } from '../../models/chat';
import { ChatStreamService } from './chat-stream';
import { ChatHistoryStore } from '../../../shared/services/chat-history-store';
import { getApiErrorMessage } from '../api-error/api-error-message';
import { SnackbarService } from '../../../shared/services/snackbar';

interface QueuedTurn {
  content: string;
  assistantId: string;
  resolve: () => void;
}

@Service()
export class ChatMessageSender {
  private readonly stream = inject(ChatStreamService);
  private readonly conversations = inject(ConversationsService);
  private readonly history = inject(ChatHistoryStore);
  private readonly router = inject(Router);
  private readonly snackbar = inject(SnackbarService);

  private readonly pendingMessages = signal<ChatMessage[]>([]);
  private readonly pendingChatId = signal<string | undefined>(undefined);
  private readonly queue: QueuedTurn[] = [];
  private processing = false;
  private cancelRequested = false;
  private controller: AbortController | null = null;

  readonly messages = this.pendingMessages.asReadonly();
  readonly chatId = this.pendingChatId.asReadonly();
  readonly sending = signal(false);
  readonly queuedCount = signal(0);

  /**
   * Stop the active request AND drop queued turns. The backend may continue
   * computing after the browser aborts; sending another request immediately
   * could otherwise read an inconsistent conversation history.
   */
  cancel(): void {
    if (!this.processing) return;
    this.cancelRequested = true;
    this.controller?.abort();
    this.failQueue('Invio annullato.');
  }

  /**
   * Accept additional turns immediately. The backend RAG agent must process
   * messages for a conversation in sequence to preserve history and citations.
   */
  send(content: string, chatId: string | undefined): Promise<void> {
    const text = content.trim();
    if (!text) return Promise.resolve();

    if (this.processing) {
      // This sender belongs to one active chat. Never put a turn from a
      // different chat in its queue.
      if (chatId && this.pendingChatId() && chatId !== this.pendingChatId()) {
        this.snackbar.warning('Attendi che termini la risposta nell’altra conversazione.');
        return Promise.resolve();
      }
    } else if (chatId !== this.pendingChatId()) {
      this.pendingChatId.set(chatId);
      this.pendingMessages.set([]);
    }

    const user = makeMessage('user', text, 'complete');
    const assistant = makeMessage('assistant', '', 'queued');
    this.pendingMessages.update((items) => [...items, user, assistant]);

    return new Promise<void>((resolve) => {
      this.queue.push({ content: text, assistantId: assistant.id, resolve });
      this.queuedCount.set(this.queue.length);
      if (!this.processing) void this.drainQueue();
    });
  }

  private async drainQueue(): Promise<void> {
    if (this.processing) return;
    this.processing = true;
    this.cancelRequested = false;
    this.sending.set(true);

    try {
      let id = this.pendingChatId();
      if (!id) {
        try {
          const conversation = await firstValueFrom(
            this.conversations.createConversationConversationsPost(),
          );
          id = conversation.id;
          this.pendingChatId.set(id);
          if (this.cancelRequested) return;
          await this.router.navigate(['/shell/chat'], {
            queryParams: { chat_id: id },
          });
          this.history.refresh();
        } catch (error: unknown) {
          const message = getApiErrorMessage(error);
          this.failQueue(message);
          this.snackbar.error(message, 'Creazione conversazione fallita');
          return;
        }
      }

      while (this.queue.length && !this.cancelRequested) {
        const turn = this.queue.shift()!;
        this.queuedCount.set(this.queue.length);
        const controller = new AbortController();
        this.controller = controller;
        this.patch(turn.assistantId, { status: 'streaming' });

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
              this.patch(turn.assistantId, { content: assistantText });
            } else if (event.type === 'citations') {
              citations = event.references;
              this.patch(turn.assistantId, { citations });
            } else if (event.type === 'error') {
              throw new Error(event.message);
            } else if (event.type === 'done') {
              completed = true;
            }
          }

          if (controller.signal.aborted) {
            this.patch(turn.assistantId, {
              content: 'Risposta interrotta.',
              status: 'error',
            });
          } else if (!completed) {
            throw new Error('Stream terminato senza conferma.');
          } else {
            this.patch(turn.assistantId, {
              content: assistantText,
              status: 'complete',
              citations,
            });
            this.history.refresh();
          }
        } catch (error: unknown) {
          if (controller.signal.aborted) {
            this.patch(turn.assistantId, {
              content: 'Risposta interrotta.',
              status: 'error',
            });
          } else {
            const message = getApiErrorMessage(error);
            this.patch(turn.assistantId, {
              content: assistantText || message,
              status: 'error',
            });
            this.snackbar.error(message, 'Invio messaggio fallito');
          }
        } finally {
          this.controller = null;
          turn.resolve();
        }
      }
    } finally {
      if (this.queue.length) this.failQueue('Invio annullato.');
      this.queuedCount.set(0);
      this.processing = false;
      this.cancelRequested = false;
      this.sending.set(false);
    }
  }

  private failQueue(message: string): void {
    for (const item of this.queue.splice(0)) {
      this.patch(item.assistantId, { content: message, status: 'error' });
      item.resolve();
    }
    this.queuedCount.set(0);
  }

  private patch(id: string, patch: Partial<ChatMessage>): void {
    this.pendingMessages.update((items) =>
      items.map((item) => (item.id === id ? { ...item, ...patch } : item)),
    );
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

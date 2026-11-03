import { inject, Service, signal } from '@angular/core';
import { Router } from '@angular/router';
import { firstValueFrom } from 'rxjs';
import { ConversationsService } from '../../../api';
import { ChatCitation, ChatMessage } from '../../models/chat';
import { ChatStreamService } from './chat-stream';
import { ChatHistoryStore } from '../../../shared/services/chat-history-store';
import { getApiErrorMessage } from '../api-error/api-error-message';
import { SnackbarService } from '../../../shared/services/snackbar';

@Service()
export class ChatMessageSender {
  private readonly stream = inject(ChatStreamService);
  private readonly conversations = inject(ConversationsService);
  private readonly history = inject(ChatHistoryStore);
  private readonly router = inject(Router);
  private readonly snackbar = inject(SnackbarService);
  private readonly pendingMessages = signal<ChatMessage[]>([]);
  private readonly pendingChatId = signal<string | undefined>(undefined);
  private controller: AbortController | null = null;

  readonly messages = this.pendingMessages.asReadonly();
  readonly chatId = this.pendingChatId.asReadonly();
  readonly sending = signal(false);

  cancel(): void {
    this.controller?.abort();
  }

  async send(content: string, chatId: string | undefined): Promise<void> {
    if (!content.trim() || this.sending()) return;
    this.sending.set(true);
    const controller = new AbortController();
    this.controller = controller;
    let assistantText = '';
    let citations: ChatCitation[] = [];
    let completed = false;
    try {
      let id = chatId;
      if (!id) {
        const conversation = await firstValueFrom(
          this.conversations.createConversationConversationsPost(),
        );
        id = conversation.id;
        await this.router.navigate(['/shell/chat'], {
          queryParams: { chat_id: id },
        });
        this.history.refresh();
      }
      if (controller.signal.aborted) return;

      this.pendingChatId.set(id);
      this.pendingMessages.update((items) => [
        ...items,
        makeMessage('user', content, 'complete'),
        makeMessage('assistant', '', 'streaming'),
      ]);
      const assistantId = this.pendingMessages().at(-1)!.id;

      for await (const event of this.stream.streamChat(
        id,
        content,
        controller.signal,
      )) {
        if (event.type === 'content') {
          assistantText += event.delta;
          this.patch(assistantId, { content: assistantText });
        } else if (event.type === 'citations') {
          citations = event.references;
          this.patch(assistantId, { citations });
        } else if (event.type === 'error') {
          throw new Error(event.message);
        } else if (event.type === 'done') {
          completed = true;
        }
      }
      if (!completed) throw new Error('Stream terminato senza conferma.');
      this.patch(assistantId, {
        content: assistantText,
        status: 'complete',
        citations,
      });
      this.history.refresh();
    } catch (error: unknown) {
      if (controller.signal.aborted) {
        this.pendingMessages.update((items) =>
          items.filter(
            (m) => !(m.role === 'assistant' && m.status === 'streaming'),
          ),
        );
      } else {
        const message = getApiErrorMessage(error);
        const candidate = [...this.pendingMessages()]
          .reverse()
          .find(
            (m: ChatMessage) =>
              m.role === 'assistant' && m.status === 'streaming',
          );
        if (candidate)
          this.patch(candidate.id, {
            content: assistantText || message,
            status: 'error',
          });
        this.snackbar.error(message, 'Invio messaggio fallito');
      }
    } finally {
      if (this.controller === controller) this.controller = null;
      this.sending.set(false);
    }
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

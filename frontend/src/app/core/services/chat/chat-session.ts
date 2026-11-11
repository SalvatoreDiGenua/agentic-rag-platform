import { computed, inject, Service, Signal } from '@angular/core';
import { rxResource } from '@angular/core/rxjs-interop';
import { ConversationsService, ConversationMessage } from '../../../api';
import { ChatMessage } from '../../models/chat';
import { ChatMessageSender, ChatScopeMode } from './chat-message-sender';

@Service()
export class ChatSession {
  private readonly conversations = inject(ConversationsService);
  private readonly sender = inject(ChatMessageSender);
  isSending(
    chatId: string | undefined,
    collectionId?: string,
    mode?: ChatScopeMode,
  ): boolean {
    return this.sender.isSending(chatId, collectionId, mode);
  }

  queuedCount(
    chatId: string | undefined,
    collectionId?: string,
    mode?: ChatScopeMode,
  ): number {
    return this.sender.queuedCountFor(chatId, collectionId, mode);
  }

  createResource(
    chatId: Signal<string | undefined>,
    collectionId: Signal<string | undefined>,
    mode: Signal<ChatScopeMode>,
  ) {
    const resource = rxResource({
      params: () => (chatId() ? { chatId: chatId()! } : undefined),
      stream: ({ params }) =>
        this.conversations.getConversationConversationsConversationIdGet(
          params.chatId,
        ),
    });
    const messages = computed(() => {
      // A new conversation must be empty, even if the route just switched
      // away from a different chat whose HTTP request is still running.
      if (!chatId())
        return this.sender.messagesFor(undefined, collectionId(), mode());

      const conversation = resource.value();
      const serverMessages = (conversation?.messages ?? []).map(
        conversationMessageToChat,
      );
      const pending = this.sender.messagesFor(chatId());
      return mergeMessages(serverMessages, pending);
    });
    return { resource, messages };
  }

  cancel(
    chatId: string | undefined,
    collectionId?: string,
    mode?: ChatScopeMode,
  ): void {
    this.sender.cancel(chatId, collectionId, mode);
  }
  send(
    content: string,
    chatId: string | undefined,
    collectionId?: string,
    mode?: ChatScopeMode,
  ): Promise<void> {
    return this.sender.send(content, chatId, collectionId, mode);
  }
}

function conversationMessageToChat(message: ConversationMessage): ChatMessage {
  return {
    id: message.id ?? crypto.randomUUID(),
    role: message.role === 'user' ? 'user' : 'assistant',
    content: message.content,
    time: message.created_at ?? new Date().toISOString(),
    status: 'complete',
    toolActivity: message.tool_activity,
    verificationStatus: message.verification_status ?? undefined,
    agentType: message.agent_type ?? undefined,
    citations: (message.resources ?? []).map((resource) => ({
      document_id: resource.document_id,
      filename: resource.document_name,
      page_number: resource.page_number ?? 1,
      text_quote: resource.text,
      bounding_regions: [],
    })),
  };
}

function mergeMessages(
  server: ChatMessage[],
  pending: ChatMessage[],
): ChatMessage[] {
  if (!pending.length) return server;
  const consumed = new Set<number>();
  const visible = pending.filter((m) => {
    const index = server.findIndex(
      (s, i) =>
        !consumed.has(i) &&
        m.status === 'complete' &&
        (m.persistedId
          ? s.id === m.persistedId
          : s.role === m.role && s.content === m.content),
    );
    if (index < 0) return true;
    consumed.add(index);
    return false;
  });
  return [...server, ...visible];
}

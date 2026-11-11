import { computed, inject, Service, signal } from '@angular/core';
import { rxResource } from '@angular/core/rxjs-interop';

import { ConversationsService } from '../../api';
import { ChatHistoryItem } from '../../core/models/chat';

@Service()
export class ChatHistoryStore {
  private readonly chatService = inject(ConversationsService);

  readonly collectionId = signal<string | undefined>(undefined);

  private readonly resource = rxResource({
    params: () => ({ collectionId: this.collectionId() }),
    stream: ({ params }) =>
      this.chatService.getAllConversationsConversationsGet(params.collectionId),
  });

  readonly items = computed<ChatHistoryItem[]>(() => {
    const value = this.resource.value();

    return (value ?? [])
      .map((v) => ({
        id: v.id,
        collectionId: v.collection_id ?? undefined,
        title:
          v.messages
            ?.find((m) => m.role === 'user')
            ?.content.trim()
            .slice(0, 80) || 'Nuova conversazione',
        preview:
          [...(v.messages ?? [])].reverse().find((m) => m.role === 'assistant')
            ?.content ?? '',
        createdAt: v.created_at,
      }))
      .sort(
        (prev: ChatHistoryItem, next: ChatHistoryItem) =>
          new Date(next.createdAt).getTime() -
          new Date(prev.createdAt).getTime(),
      );
  });

  readonly loading = computed(() => this.resource.isLoading());

  readonly error = computed(() => this.resource.error());

  refresh(): void {
    this.resource.reload();
  }
}

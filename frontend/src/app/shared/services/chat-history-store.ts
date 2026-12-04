import { computed, DestroyRef, inject, Service, signal } from '@angular/core';
import { rxResource, takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { finalize, type Subscription } from 'rxjs';

import { ConversationsService, type ConversationHistoryPage } from '../../api';
import { ChatHistoryItem } from '../../core/models/chat';

@Service()
export class ChatHistoryStore {
  private readonly chatService = inject(ConversationsService);
  private readonly destroyRef = inject(DestroyRef);

  readonly collectionId = signal<string | undefined>(undefined);
  private readonly resource = rxResource({
    stream: () => this.chatService.listConversationHistory(),
  });
  private readonly firstPage = computed(() =>
    this.resource.hasValue() ? this.resource.value() : undefined,
  );
  private readonly older = signal<ConversationHistoryPage | undefined>(
    undefined,
  );
  private readonly nextCursor = computed(
    () => (this.older() ?? this.firstPage())?.next_cursor,
  );
  private moreRequest?: Subscription;

  readonly items = computed<ChatHistoryItem[]>(() =>
    [...(this.firstPage()?.items ?? []), ...(this.older()?.items ?? [])].map(
      (item) => ({
        id: item.id,
        collectionId: item.collection_id ?? undefined,
        title: item.title ?? 'Nuova conversazione',
        preview: item.preview,
        createdAt: item.created_at,
      }),
    ),
  );

  readonly loading = computed(() => this.resource.isLoading());
  readonly error = computed(() => this.resource.error());
  readonly hasMore = computed(() => Boolean(this.nextCursor()));
  readonly loadingMore = signal(false);
  readonly loadMoreError = signal(false);

  loadMore(): void {
    const cursor = this.nextCursor();
    if (!cursor || this.loading() || this.loadingMore()) return;

    this.loadMoreError.set(false);
    this.loadingMore.set(true);
    this.moreRequest = this.chatService
      .listConversationHistory(undefined, cursor)
      .pipe(
        takeUntilDestroyed(this.destroyRef),
        finalize(() => this.loadingMore.set(false)),
      )
      .subscribe({
        next: (page) =>
          this.older.update((previous) => ({
            items: [...(previous?.items ?? []), ...page.items],
            next_cursor: page.next_cursor,
          })),
        error: () => this.loadMoreError.set(true),
      });
  }

  refresh(): void {
    this.moreRequest?.unsubscribe();
    this.older.set(undefined);
    this.loadMoreError.set(false);
    this.resource.reload();
  }
}

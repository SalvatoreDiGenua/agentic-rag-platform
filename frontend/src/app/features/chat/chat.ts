import { Component, computed, effect, inject, input } from '@angular/core';
import { Router } from '@angular/router';
import { rxResource } from '@angular/core/rxjs-interop';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { TranslocoPipe } from '@jsverse/transloco';
import { CollectionsService } from '../../api';
import { ChatHistoryStore } from '../../shared/services/chat-history-store';
import { MatIconModule } from '@angular/material/icon';
import { MatProgressSpinnerModule } from '@angular/material/progress-spinner';

import { ChatComposer } from './components/chat-composer/chat-composer';
import { ChatHeader } from './components/chat-header/chat-header';
import { ChatMessageList } from './components/chat-message-list/chat-message-list';
import { ChatSession } from '../../core/services/chat/chat-session';
import { ChatMessageSender } from '../../core/services/chat/chat-message-sender';
import { getApiErrorMessage } from '../../core/services/api-error/api-error-message';

@Component({
  selector: 'app-chat',
  templateUrl: './chat.html',
  styleUrl: './chat.scss',
  imports: [
    MatIconModule,
    MatFormFieldModule,
    MatInputModule,
    TranslocoPipe,
    MatProgressSpinnerModule,
    ChatHeader,
    ChatMessageList,
    ChatComposer,
  ],
  providers: [ChatSession, ChatMessageSender],
})
export class Chat {
  readonly chat_id = input<string | undefined>();
  readonly collection_id = input<string | undefined>();
  private readonly router = inject(Router);
  private readonly history = inject(ChatHistoryStore);
  private readonly collectionsApi = inject(CollectionsService);
  readonly collections = rxResource({
    stream: () => this.collectionsApi.listCollectionsCollectionsGet(),
  });

  private readonly session = inject(ChatSession);
  private readonly sessionState = this.session.createResource(
    this.chat_id,
    this.collection_id,
  );

  readonly chatResource = this.sessionState.resource;
  readonly messages = this.sessionState.messages;
  readonly collectionId = computed(() =>
    this.chat_id()
      ? ((this.chatResource.hasValue()
          ? this.chatResource.value()?.collection_id
          : undefined) ?? undefined)
      : this.collection_id(),
  );
  readonly collectionOptions = computed(() =>
    this.collections.hasValue() ? this.collections.value() : [],
  );
  readonly collectionName = computed(
    () =>
      this.collectionOptions()?.find(
        (value) => value.id === this.collectionId(),
      )?.name ?? this.collectionId(),
  );

  constructor() {
    effect(() => this.history.collectionId.set(this.collectionId()));
  }

  selectCollection(event: Event): void {
    if (this.chat_id()) return;
    void this.router.navigate(['/shell/chat'], {
      queryParams: {
        collection_id: (event.target as HTMLSelectElement).value || undefined,
      },
    });
  }

  readonly loading = this.chatResource.isLoading;
  readonly loadError = this.chatResource.error;
  // Status is scoped to the *selected* conversation. Angular reuses this
  // component on chat_id changes, so a background request must not lock
  // the composer or show Stop in another conversation.
  readonly sending = computed(() =>
    this.session.isSending(this.chat_id(), this.collectionId()),
  );
  readonly queuedCount = computed(() =>
    this.session.queuedCount(this.chat_id(), this.collectionId()),
  );

  readonly canCompose = computed(
    () =>
      !this.chat_id() ||
      this.sending() ||
      (!this.loading() && !this.loadError()),
  );

  readonly loadErrorMessage = computed(() => {
    const error = this.loadError();

    return error ? getApiErrorMessage(error) : null;
  });

  sendMessage(content: string): void {
    void this.session.send(content, this.chat_id(), this.collectionId());
  }

  cancelMessage(): void {
    this.session.cancel(this.chat_id(), this.collectionId());
  }
}

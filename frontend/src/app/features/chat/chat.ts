import { Component, computed, effect, inject, input } from '@angular/core';
import { Router } from '@angular/router';
import { rxResource } from '@angular/core/rxjs-interop';
import { MatButtonModule } from '@angular/material/button';
import { TranslocoPipe, TranslocoService } from '@jsverse/transloco';
import { CollectionsService } from '../../api';
import { ChatHistoryStore } from '../../shared/services/chat-history-store';
import { MatIconModule } from '@angular/material/icon';
import { MatProgressSpinnerModule } from '@angular/material/progress-spinner';

import { ChatComposer } from './components/chat-composer/chat-composer';
import { ChatHeader } from './components/chat-header/chat-header';
import { ChatMessageList } from './messages/chat-message-list';
import { ChatSession } from './state/chat-session';
import { ChatSourceScope } from './citations/chat-source-scope';
import { ChatMessageSender, ChatScopeMode } from './state/chat-message-sender';
import { getApiErrorMessage } from '../../core/services/api-error/api-error-message';

@Component({
  selector: 'app-chat',
  templateUrl: './chat.html',
  styleUrl: './chat.scss',
  imports: [
    MatIconModule,
    MatButtonModule,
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
  readonly scope = input<string | undefined>();
  readonly scopeMode = computed<ChatScopeMode>(() =>
    this.chat_id()
      ? (this.persistedMode() ?? 'manual')
      : this.collection_id() || this.scope() === 'independent'
        ? 'manual'
        : 'automatic',
  );
  private readonly router = inject(Router);
  private readonly transloco = inject(TranslocoService);
  private readonly history = inject(ChatHistoryStore);
  private readonly collectionsApi = inject(CollectionsService);
  readonly collections = rxResource({
    stream: () => this.collectionsApi.listCollectionsCollectionsGet(),
  });

  private readonly session = inject(ChatSession);
  private readonly sender = inject(ChatMessageSender);
  private readonly sessionState = this.session.createResource(
    this.chat_id,
    this.collection_id,
    this.scopeMode,
  );

  readonly chatResource = this.sessionState.resource;
  readonly messages = computed(() =>
    this.routing()
      ? this.sessionState
          .messages()
          .filter((message) => message.status !== 'queued')
      : this.sessionState.messages(),
  );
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
  readonly sourceScope = computed<ChatSourceScope>(() => {
    const collectionId = this.collectionId();
    if (collectionId) {
      return {
        kind: 'collection',
        id: collectionId,
        name: this.collectionName(),
      };
    }
    const independent = this.chat_id()
      ? this.chatResource.hasValue() &&
        this.chatResource.value()?.collection_id === null
      : this.scope() === 'independent';
    return independent ? { kind: 'independent' } : { kind: 'unknown' };
  });

  constructor() {
    effect(() => this.history.collectionId.set(this.collectionId()));
  }

  readonly routing = computed(() =>
    this.sender.routingFor(
      this.chat_id(),
      this.collectionId(),
      this.scopeMode(),
    ),
  );
  readonly persistedMode = computed(() =>
    this.chatResource.hasValue()
      ? this.chatResource.value()?.routing?.mode
      : undefined,
  );

  selectScope(choice: { mode: ChatScopeMode; collectionId?: string }): void {
    if (this.chat_id()) return;
    if (this.routing()) {
      if (choice.mode === 'manual')
        this.sender.resolveRouting(
          choice.collectionId,
          this.collectionId(),
          this.scopeMode(),
        );
      return;
    }
    void this.router.navigate(['/shell/chat'], {
      queryParams: {
        collection_id: choice.collectionId,
        scope:
          choice.mode === 'manual' && !choice.collectionId
            ? 'independent'
            : undefined,
      },
    });
  }

  newChat(): void {
    void this.router.navigate(['/shell/chat']);
  }

  readonly loading = this.chatResource.isLoading;
  readonly loadError = this.chatResource.error;
  // Status is scoped to the *selected* conversation. Angular reuses this
  // component on chat_id changes, so a background request must not lock
  // the composer or show Stop in another conversation.
  readonly sending = computed(() =>
    this.sender.isSending(
      this.chat_id(),
      this.collectionId(),
      this.scopeMode(),
    ),
  );
  readonly queuedCount = computed(() =>
    this.sender.queuedCountFor(
      this.chat_id(),
      this.collectionId(),
      this.scopeMode(),
    ),
  );

  readonly canCompose = computed(
    () =>
      !this.routing() &&
      (!this.chat_id() ||
        this.sending() ||
        (!this.loading() && !this.loadError())),
  );

  readonly loadErrorMessage = computed(() => {
    const error = this.loadError();

    return error ? getApiErrorMessage(error) : null;
  });

  sendMessage(content: string): void {
    void this.sender.send(
      content,
      this.chat_id(),
      this.collectionId(),
      this.scopeMode(),
    );
  }

  sendSuggestion(key: string): void {
    this.sendMessage(this.transloco.translate(key));
  }

  cancelMessage(): void {
    this.sender.cancel(this.chat_id(), this.collectionId(), this.scopeMode());
  }

  retryRouting(): void {
    this.sender.retryRouting(this.collectionId(), this.scopeMode());
  }
}

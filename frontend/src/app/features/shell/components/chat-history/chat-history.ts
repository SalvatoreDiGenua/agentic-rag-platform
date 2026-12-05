import { Component, computed, inject, signal } from '@angular/core';
import {
  ActivatedRoute,
  Router,
  RouterLink,
  RouterLinkActive,
} from '@angular/router';
import { createRequestLockContext, RequestLockService } from 'ngx-request-lock';
import { firstValueFrom } from 'rxjs';
import { ConversationsService } from '../../../../api';
import { SnackbarService } from '../../../../shared/services/snackbar';
import { DatePipe } from '@angular/common';

import { MatIconModule } from '@angular/material/icon';
import { MatButtonModule } from '@angular/material/button';
import { MatProgressSpinnerModule } from '@angular/material/progress-spinner';
import { ChatHistoryStore } from '../../../../shared/services/chat-history-store';
import { TranslocoPipe, TranslocoService } from '@jsverse/transloco';

const DELETE_CONVERSATION_LOCK_ID = 'delete-conversation';

@Component({
  selector: 'app-chat-history',
  templateUrl: './chat-history.html',
  styleUrl: './chat-history.scss',
  imports: [
    RouterLink,
    MatButtonModule,
    DatePipe,
    MatIconModule,
    MatProgressSpinnerModule,
    RouterLinkActive,
    TranslocoPipe,
  ],
})
export class ChatHistory {
  readonly route = inject(ActivatedRoute);
  readonly store = inject(ChatHistoryStore);
  readonly deletingId = signal<string | null>(null);
  private readonly redirecting = signal(false);
  private readonly deletePending = inject(RequestLockService).isPending(
    DELETE_CONVERSATION_LOCK_ID,
  );
  readonly isDeleting = computed(
    () => this.deletePending() || this.redirecting(),
  );

  private readonly conversations = inject(ConversationsService);
  private readonly router = inject(Router);
  private readonly snackbar = inject(SnackbarService);
  private readonly transloco = inject(TranslocoService);

  async deleteChat(chatId: string, title: string): Promise<void> {
    if (this.isDeleting()) return;

    if (
      !confirm(
        this.transloco.translate('common.confirmDeleteConversation', { title }),
      )
    ) {
      return;
    }

    this.deletingId.set(chatId);

    try {
      const deleted = await firstValueFrom(
        this.conversations.deleteConversationConversationsConversationIdDelete(
          chatId,
          'body',
          false,
          { context: createRequestLockContext(DELETE_CONVERSATION_LOCK_ID) },
        ),
      );

      const currentUrl = this.router.parseUrl(this.router.url);
      if (
        this.router.url.split('?')[0] === '/shell/chat' &&
        currentUrl.queryParams['chat_id'] === chatId
      ) {
        this.redirecting.set(true);
        await this.router.navigate(['/shell/chat'], {
          replaceUrl: true,
          queryParams: { collection_id: this.store.collectionId() },
        });
      }

      this.store.refresh();

      if (deleted) {
        this.snackbar.success(
          this.transloco.translate('common.conversationDeleted'),
        );
      } else {
        this.snackbar.warning(
          this.transloco.translate('common.conversationMissing'),
        );
      }
    } catch {
      this.snackbar.error(
        this.transloco.translate('common.deleteConversationError'),
      );
    } finally {
      this.redirecting.set(false);
      this.deletingId.set(null);
    }
  }
}

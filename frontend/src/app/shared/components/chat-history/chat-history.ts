import {
  ChangeDetectionStrategy,
  Component,
  computed,
  inject,
  signal,
} from '@angular/core';
import {
  ActivatedRoute,
  Router,
  RouterLink,
  RouterLinkActive,
} from '@angular/router';
import { createRequestLockContext, RequestLockService } from 'ngx-request-lock';
import { firstValueFrom } from 'rxjs';
import { ConversationsService } from '../../../api';
import { SnackbarService } from '../../services/snackbar';
import { DatePipe } from '@angular/common';

import { MatIconModule } from '@angular/material/icon';
import { MatButtonModule } from '@angular/material/button';
import { MatProgressSpinnerModule } from '@angular/material/progress-spinner';
import { ChatHistoryStore } from '../../services/chat-history-store';

const DELETE_CONVERSATION_LOCK_ID = 'delete-conversation';

@Component({
  selector: 'app-chat-history',
  templateUrl: './chat-history.html',
  styleUrl: './chat-history.scss',
  changeDetection: ChangeDetectionStrategy.OnPush,
  imports: [
    RouterLink,
    MatButtonModule,
    DatePipe,
    MatIconModule,
    MatProgressSpinnerModule,
    RouterLinkActive,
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

  async deleteChat(chatId: string, title: string): Promise<void> {
    if (this.isDeleting()) return;

    if (!confirm(`Eliminare definitivamente la conversazione "${title}"?`)) {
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

      // Redirect only if the deleted conversation is still the active one.
      // Navigating to /shell/chat removes the chat_id query parameter.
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
        this.snackbar.success('Conversazione eliminata.');
      } else {
        this.snackbar.warning('La conversazione non esiste più.');
      }
    } catch {
      this.snackbar.error('Impossibile eliminare la conversazione. Riprova.');
    } finally {
      this.redirecting.set(false);
      this.deletingId.set(null);
    }
  }
}

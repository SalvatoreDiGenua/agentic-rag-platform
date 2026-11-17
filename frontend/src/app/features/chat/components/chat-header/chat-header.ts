import { Component, input, output } from '@angular/core';
import { MatIconModule } from '@angular/material/icon';
import { MatMenuModule } from '@angular/material/menu';
import { TranslocoPipe } from '@jsverse/transloco';
import { Collection } from '../../../../api';
import { ChatScopeMode } from '../../../../core/services/chat/chat-message-sender';

@Component({
  selector: 'app-chat-header',
  templateUrl: './chat-header.html',
  imports: [MatIconModule, MatMenuModule, TranslocoPipe],
})
export class ChatHeader {
  readonly collections = input<Collection[]>([]);
  readonly collectionId = input<string | undefined>();
  readonly collectionName = input<string | undefined>();
  readonly mode = input<ChatScopeMode>('automatic');
  readonly persistedMode = input<ChatScopeMode | undefined>();
  readonly immutable = input(false);
  readonly resolving = input(false);
  readonly collectionsError = input(false);
  readonly scopeChange = output<{
    mode: ChatScopeMode;
    collectionId?: string;
  }>();
  readonly newChat = output<void>();
  readonly retryCollections = output<void>();
}

import { DatePipe } from '@angular/common';
import { Component, computed, input } from '@angular/core';
import { MatIconModule } from '@angular/material/icon';
import { MarkdownComponent } from 'ngx-markdown';
import { AGENT_LABELS } from '../../../core/models/agent';
import { ChatSourceScope } from '../citations/chat-source-scope';
import { ChatMessage as ChatMessageModel } from '../../../core/models/chat';
import { ChatCitations } from '../citations/chat-citations';
import { ChatToolActivity } from './chat-tool-activity';
import { TranslocoPipe } from '@jsverse/transloco';

@Component({
  selector: 'app-chat-message',
  templateUrl: './chat-message.html',
  styleUrls: ['./chat-message.scss', './chat-markdown.scss'],
  imports: [
    DatePipe,
    MatIconModule,
    MarkdownComponent,
    ChatCitations,
    ChatToolActivity,
    TranslocoPipe,
  ],
})
export class ChatMessage {
  readonly message = input.required<ChatMessageModel>();
  readonly sourceScope = input<ChatSourceScope>({ kind: 'unknown' });
  protected readonly agentLabels = AGENT_LABELS;

  readonly isUser = computed(() => this.message().role === 'user');
  readonly isAssistant = computed(() => this.message().role === 'assistant');
  readonly verificationBadge = computed(() => {
    const { role, status, verificationStatus } = this.message();
    if (role !== 'assistant' || status !== 'complete') return null;
    if (
      !verificationStatus ||
      verificationStatus === 'verified' ||
      verificationStatus === 'not_required'
    ) {
      return null;
    }
    return verificationStatus === 'partial_verified'
      ? 'chatRouting.partialCoverage'
      : 'chatRouting.unverifiedResponse';
  });
}

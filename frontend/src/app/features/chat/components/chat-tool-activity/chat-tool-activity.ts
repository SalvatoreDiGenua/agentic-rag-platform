import { Component, input, linkedSignal } from '@angular/core';
import { MatExpansionModule } from '@angular/material/expansion';
import { MatIconModule } from '@angular/material/icon';
import type { AgentToolStep } from '../../../../api';
import type { ChatMessage } from '../../../../core/models/chat';

@Component({
  selector: 'app-chat-tool-activity',
  imports: [MatExpansionModule, MatIconModule],
  templateUrl: './chat-tool-activity.html',
})
export class ChatToolActivity {
  readonly steps = input.required<AgentToolStep[]>();
  readonly messageStatus = input.required<ChatMessage['status']>();

  protected readonly expanded = linkedSignal({
    source: this.messageStatus,
    computation: (status, previous) =>
      previous?.value ?? status === 'streaming',
  });
}

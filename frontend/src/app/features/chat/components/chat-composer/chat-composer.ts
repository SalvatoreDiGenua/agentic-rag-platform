import { Component, computed, input, output, signal } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatIconModule } from '@angular/material/icon';
import { MatInputModule } from '@angular/material/input';
import { TranslocoPipe } from '@jsverse/transloco';

@Component({
  selector: 'app-chat-composer',
  templateUrl: './chat-composer.html',
  styleUrl: './chat-composer.scss',
  imports: [
    MatFormFieldModule,
    MatInputModule,
    MatButtonModule,
    MatIconModule,
    TranslocoPipe,
  ],
})
export class ChatComposer {
  readonly processing = input(false);
  readonly queuedCount = input(0);
  readonly canCompose = input(true);
  readonly sendMessage = output<string>();
  readonly cancelMessage = output<void>();

  readonly draft = signal('');

  readonly canSend = computed(
    () => this.canCompose() && this.draft().trim().length > 0,
  );

  updateDraft(event: Event): void {
    const textarea = event.target as HTMLTextAreaElement;
    this.draft.set(textarea.value);
  }

  handleKeydown(event: KeyboardEvent): void {
    if (event.key !== 'Enter' || event.shiftKey || event.isComposing) {
      return;
    }

    event.preventDefault();
    this.submit();
  }

  submit(): void {
    const content = this.draft().trim();

    if (!content || !this.canCompose()) return;

    // Sending another message while the assistant is busy queues a turn.
    // Do not block editing or replace the send button with a stop button.
    this.sendMessage.emit(content);
    this.draft.set('');
  }

  cancel(): void {
    if (this.processing()) this.cancelMessage.emit();
  }
}

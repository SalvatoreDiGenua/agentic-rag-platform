import {
  afterNextRender,
  Component,
  DestroyRef,
  ElementRef,
  inject,
  input,
} from '@angular/core';

import { ChatSourceScope } from '../citations/chat-source-scope';
import { ChatMessage as ChatMessageModel } from '../../../core/models/chat';
import { ChatMessage } from './chat-message';

const SCROLL_BOTTOM_THRESHOLD = 80;

@Component({
  selector: 'app-chat-message-list',
  templateUrl: './chat-message-list.html',
  imports: [ChatMessage],
})
export class ChatMessageList {
  readonly messages = input.required<ChatMessageModel[]>();
  readonly sourceScope = input<ChatSourceScope>({ kind: 'unknown' });

  readonly scrollContainer = input.required<HTMLElement>();

  private readonly elementRef = inject(ElementRef<HTMLElement>);
  private readonly destroyRef = inject(DestroyRef);

  constructor() {
    afterNextRender(() => {
      const messageList = this.elementRef.nativeElement;
      const scrollContainer = this.scrollContainer();

      let shouldStickToBottom = true;

      const updateScrollState = () => {
        shouldStickToBottom =
          scrollContainer.scrollHeight -
            scrollContainer.scrollTop -
            scrollContainer.clientHeight <=
          SCROLL_BOTTOM_THRESHOLD;
      };

      const scrollToBottom = () => {
        if (!shouldStickToBottom) {
          return;
        }

        scrollContainer.scrollTo({
          top: scrollContainer.scrollHeight,
          behavior: 'auto',
        });
      };

      const resizeObserver = new ResizeObserver(scrollToBottom);

      scrollContainer.addEventListener('scroll', updateScrollState, {
        passive: true,
      });
      resizeObserver.observe(messageList);

      scrollToBottom();

      this.destroyRef.onDestroy(() => {
        scrollContainer.removeEventListener('scroll', updateScrollState);
        resizeObserver.disconnect();
      });
    });
  }
}

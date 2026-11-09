import { TestBed } from '@angular/core/testing';
import { signal } from '@angular/core';
import { vi } from 'vitest';
import { Chat } from './chat';
import { ChatSession } from '../../core/services/chat/chat-session';
import { ChatMessageSender } from '../../core/services/chat/chat-message-sender';

describe('Chat: switching between conversations', () => {
  it('keeps New chat editable while the previous conversation is processing', () => {
    const busyConversations = signal<Record<string, boolean>>({
      'chat-1': true,
    });
    const session = {
      createResource: vi.fn(() => ({
        resource: {
          isLoading: () => false,
          error: () => null,
        },
        messages: () => [],
      })),
      isSending: (id: string | undefined) =>
        busyConversations()[id ?? ''] ?? false,
      queuedCount: () => 0,
      send: vi.fn(async () => undefined),
      cancel: vi.fn(),
    };

    TestBed.configureTestingModule({});
    TestBed.overrideComponent(Chat, {
      set: {
        template: '',
        providers: [
          { provide: ChatSession, useValue: session },
          { provide: ChatMessageSender, useValue: {} },
        ],
      },
    });

    const fixture = TestBed.createComponent(Chat);
    fixture.componentRef.setInput('chat_id', 'chat-1');
    fixture.detectChanges();
    expect(fixture.componentInstance.sending()).toBe(true);
    expect(fixture.componentInstance.canCompose()).toBe(true);

    fixture.componentInstance.sendMessage('Quali componenti?');
    expect(session.send).toHaveBeenCalledWith('Quali componenti?', 'chat-1');

    // The router reuses the same component while changing only chat_id.
    fixture.componentRef.setInput('chat_id', undefined);
    fixture.detectChanges();
    expect(fixture.componentInstance.sending()).toBe(false);
    expect(fixture.componentInstance.queuedCount()).toBe(0);
    expect(fixture.componentInstance.canCompose()).toBe(true);

    // Stop from the new chat must not abort the background reply.
    fixture.componentInstance.cancelMessage();
    expect(session.cancel).toHaveBeenCalledWith(undefined);

    fixture.componentRef.setInput('chat_id', 'chat-2');
    fixture.detectChanges();
    expect(fixture.componentInstance.sending()).toBe(false);
    expect(fixture.componentInstance.canCompose()).toBe(true);

    // Switching back to the first chat restores its own progress indicator.
    fixture.componentRef.setInput('chat_id', 'chat-1');
    fixture.detectChanges();
    expect(fixture.componentInstance.sending()).toBe(true);
  });
});

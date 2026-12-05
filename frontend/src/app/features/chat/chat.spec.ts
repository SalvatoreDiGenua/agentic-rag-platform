import { TestBed } from '@angular/core/testing';
import { signal } from '@angular/core';
import { of } from 'rxjs';
import { Router } from '@angular/router';
import { CollectionsService } from '../../api';
import { ChatHistoryStore } from '../../shared/services/chat-history-store';
import { vi } from 'vitest';
import { Chat } from './chat';
import { ChatSession } from './state/chat-session';
import { ChatMessageSender } from './state/chat-message-sender';
import { TranslocoTestingModule } from '@jsverse/transloco';
import { Subject } from 'rxjs';

describe('Chat: switching between conversations', () => {
  it('shows a scoped collection in the compact header after the asynchronous options arrive', async () => {
    const collections = new Subject<{ id: string; name: string }[]>();
    TestBed.configureTestingModule({
      imports: [
        TranslocoTestingModule.forRoot({
          langs: { en: {} },
          translocoConfig: { defaultLang: 'en', availableLangs: ['en'] },
          preloadLangs: true,
        }),
      ],
      providers: [
        { provide: Router, useValue: { navigate: vi.fn() } },
        {
          provide: CollectionsService,
          useValue: { listCollectionsCollectionsGet: () => collections },
        },
        {
          provide: ChatHistoryStore,
          useValue: { collectionId: signal<string | undefined>(undefined) },
        },
      ],
    });
    TestBed.overrideComponent(Chat, {
      set: {
        providers: [
          {
            provide: ChatMessageSender,
            useValue: {
              routingFor: () => null,
              isSending: () => false,
              queuedCountFor: () => 0,
            },
          },
          {
            provide: ChatSession,
            useValue: {
              createResource: () => ({
                resource: {
                  isLoading: () => false,
                  error: () => null,
                  hasValue: () => false,
                },
                messages: () => [],
              }),
            },
          },
        ],
      },
    });
    const fixture = TestBed.createComponent(Chat);
    fixture.componentRef.setInput('collection_id', 'collection-A');
    TestBed.tick();
    collections.next([{ id: 'collection-A', name: 'Energy' }]);
    await fixture.whenStable();
    const header = (fixture.nativeElement as HTMLElement).querySelector(
      'app-chat-header',
    );
    expect(header?.textContent).toContain('Energy');
    expect(
      header?.querySelector('button')?.getAttribute('aria-label'),
    ).toContain('Energy');
    expect(
      (fixture.nativeElement as HTMLElement).querySelector('select'),
    ).toBeNull();
  });

  it('keeps New chat editable while the previous conversation is processing', () => {
    const busyConversations = signal<Record<string, boolean>>({
      'chat-1': true,
    });
    const session = {
      createResource: vi.fn(() => ({
        resource: {
          isLoading: () => false,
          error: () => null,
          hasValue: () => true,
          value: () => ({ collection_id: 'collection-persisted' }),
        },
        messages: () => [],
      })),
    };
    const sender = {
      routingFor: () => null,
      isSending: (id: string | undefined) =>
        busyConversations()[id ?? ''] ?? false,
      queuedCountFor: () => 0,
      send: vi.fn(async () => undefined),
      cancel: vi.fn(),
    };

    TestBed.configureTestingModule({
      imports: [
        TranslocoTestingModule.forRoot({
          langs: { en: {} },
          translocoConfig: { defaultLang: 'en', availableLangs: ['en'] },
          preloadLangs: true,
        }),
      ],
      providers: [
        { provide: Router, useValue: { navigate: vi.fn() } },
        {
          provide: CollectionsService,
          useValue: { listCollectionsCollectionsGet: () => of([]) },
        },
        {
          provide: ChatHistoryStore,
          useValue: { collectionId: signal<string | undefined>(undefined) },
        },
      ],
    });
    TestBed.overrideComponent(Chat, {
      set: {
        template: '',
        providers: [
          { provide: ChatSession, useValue: session },
          { provide: ChatMessageSender, useValue: sender },
        ],
      },
    });

    const fixture = TestBed.createComponent(Chat);
    fixture.componentRef.setInput('chat_id', 'chat-1');
    fixture.componentRef.setInput('collection_id', 'tampered-scope');
    fixture.detectChanges();
    expect(fixture.componentInstance.collectionId()).toBe(
      'collection-persisted',
    );
    expect(fixture.componentInstance.sending()).toBe(true);
    expect(fixture.componentInstance.canCompose()).toBe(true);

    fixture.componentInstance.sendMessage('Quali componenti?');
    expect(sender.send).toHaveBeenCalledWith(
      'Quali componenti?',
      'chat-1',
      'collection-persisted',
      'manual',
    );

    // The router reuses the same component while changing only chat_id.
    fixture.componentRef.setInput('chat_id', undefined);
    fixture.componentRef.setInput('collection_id', undefined);
    fixture.detectChanges();
    expect(fixture.componentInstance.sending()).toBe(false);
    expect(fixture.componentInstance.queuedCount()).toBe(0);
    expect(fixture.componentInstance.canCompose()).toBe(true);

    // Stop from the new chat must not abort the background reply.
    fixture.componentInstance.cancelMessage();
    expect(sender.cancel).toHaveBeenCalledWith(
      undefined,
      undefined,
      'automatic',
    );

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

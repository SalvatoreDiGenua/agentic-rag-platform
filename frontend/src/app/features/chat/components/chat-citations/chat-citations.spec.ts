import { TestBed } from '@angular/core/testing';
import { MatDialog } from '@angular/material/dialog';
import { vi } from 'vitest';
import { ChatCitations } from './chat-citations';
import { ChatCitationsDetail } from '../chat-citations-detail/chat-citations-detail';
import { ChatMessage } from '../chat-message/chat-message';

describe('ChatCitations context entry', () => {
  const open = vi.fn();

  beforeEach(() => {
    open.mockReset();
    TestBed.configureTestingModule({
      providers: [{ provide: MatDialog, useValue: { open } }],
    });
    TestBed.overrideComponent(ChatCitations, {
      add: { providers: [{ provide: MatDialog, useValue: { open } }] },
    });
  });

  it('opens context with zero citations and carries the collection without fetching any catalog', () => {
    const fixture = TestBed.createComponent(ChatCitations);
    fixture.componentRef.setInput('collectionId', 'collection-a');
    fixture.componentRef.setInput('collectionName', 'Normativa');
    fixture.detectChanges();
    expect(open).not.toHaveBeenCalled();
    const button = fixture.nativeElement.querySelector(
      'button',
    ) as HTMLButtonElement;
    expect(button.textContent).toContain('Raccolta e documenti');
    button.click();
    expect(open).toHaveBeenCalledWith(
      ChatCitationsDetail,
      expect.objectContaining({
        data: {
          citations: [],
          collectionId: 'collection-a',
          collectionName: 'Normativa',
          independentDocuments: false,
        },
      }),
    );
  });

  it('offers context for completed assistant responses only, while retaining citation access', () => {
    const fixture = TestBed.createComponent(ChatMessage);
    const message = {
      id: 'm',
      role: 'assistant',
      status: 'complete',
      content: '',
      time: '2026-11-11T10:00:00Z',
      verificationStatus: 'not_required',
    };
    fixture.componentRef.setInput('message', message);
    fixture.detectChanges();
    expect(
      fixture.nativeElement.querySelector('app-chat-citations'),
    ).not.toBeNull();
    fixture.componentRef.setInput('message', {
      ...message,
      status: 'streaming',
    });
    fixture.detectChanges();
    expect(
      fixture.nativeElement.querySelector('app-chat-citations'),
    ).toBeNull();
    fixture.componentRef.setInput('message', { ...message, role: 'user' });
    fixture.detectChanges();
    expect(
      fixture.nativeElement.querySelector('app-chat-citations'),
    ).toBeNull();
  });
});

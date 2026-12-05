import { TestBed } from '@angular/core/testing';
import { MatDialog } from '@angular/material/dialog';
import { vi } from 'vitest';
import { ChatCitations } from './chat-citations';
import { ChatCitationsDetail } from './chat-citations-detail';
import { ChatMessage } from '../messages/chat-message';
import { TranslocoTestingModule } from '@jsverse/transloco';
import { italianTestTranslations } from '../../../testing/transloco-test';

describe('ChatCitations context entry', () => {
  const open = vi.fn();

  beforeEach(() => {
    open.mockReset();
    TestBed.configureTestingModule({
      imports: [
        TranslocoTestingModule.forRoot({
          langs: { it: italianTestTranslations },
          translocoConfig: { defaultLang: 'it', availableLangs: ['it'] },
          preloadLangs: true,
        }),
      ],
      providers: [{ provide: MatDialog, useValue: { open } }],
    });
    TestBed.overrideComponent(ChatCitations, {
      add: { providers: [{ provide: MatDialog, useValue: { open } }] },
    });
  });

  it('opens context with zero citations and carries the collection without fetching any catalog', () => {
    const fixture = TestBed.createComponent(ChatCitations);
    fixture.componentRef.setInput('sourceScope', {
      kind: 'collection',
      id: 'collection-a',
      name: 'Normativa',
    });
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
          scope: { kind: 'collection', id: 'collection-a', name: 'Normativa' },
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

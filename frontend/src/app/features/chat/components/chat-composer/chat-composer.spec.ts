import { TestBed } from '@angular/core/testing';
import { vi } from 'vitest';
import { ChatComposer } from './chat-composer';
import { TranslocoTestingModule } from '@jsverse/transloco';
import { italianTestTranslations } from '../../../../testing/transloco-test';

describe('ChatComposer', () => {
  beforeEach(() => {
    TestBed.configureTestingModule({
      imports: [
        TranslocoTestingModule.forRoot({
          langs: { it: italianTestTranslations },
          translocoConfig: { defaultLang: 'it', availableLangs: ['it'] },
          preloadLangs: true,
        }),
      ],
    });
  });

  it('keeps the textarea and send button available while processing a response', async () => {
    const fixture = TestBed.createComponent(ChatComposer);
    fixture.componentRef.setInput('processing', true);
    fixture.detectChanges();

    const textarea = fixture.nativeElement.querySelector(
      'textarea',
    ) as HTMLTextAreaElement;
    const sendButton = fixture.nativeElement.querySelector(
      'button[aria-label="Invia messaggio"]',
    ) as HTMLButtonElement;
    const stopButton = fixture.nativeElement.querySelector(
      'button[aria-label="Interrompi risposta e annulla i messaggi in coda"]',
    ) as HTMLButtonElement;

    expect(textarea.disabled).toBe(false);
    expect(sendButton).toBeTruthy();
    expect(stopButton).toBeTruthy();
    expect(sendButton.disabled).toBe(true);

    const sent = vi.fn();
    const stopped = vi.fn();
    fixture.componentInstance.sendMessage.subscribe(sent);
    fixture.componentInstance.cancelMessage.subscribe(stopped);

    textarea.value = 'Una seconda domanda';
    textarea.dispatchEvent(new Event('input', { bubbles: true }));
    fixture.detectChanges();

    expect(sendButton.disabled).toBe(false);
    sendButton.click();
    expect(sent).toHaveBeenCalledExactlyOnceWith('Una seconda domanda');
    expect(fixture.componentInstance.draft()).toBe('');
    expect(stopped).not.toHaveBeenCalled();

    stopButton.click();
    expect(stopped).toHaveBeenCalledOnce();
  });

  it('keeps Enter-to-send and Shift+Enter-to-newline', () => {
    const fixture = TestBed.createComponent(ChatComposer);
    const component = fixture.componentInstance;
    const sent = vi.fn();
    component.sendMessage.subscribe(sent);

    const shiftEnter = new KeyboardEvent('keydown', {
      key: 'Enter',
      shiftKey: true,
      cancelable: true,
    });
    component.draft.set('Prima domanda');
    component.handleKeydown(shiftEnter);
    expect(sent).not.toHaveBeenCalled();

    const enter = new KeyboardEvent('keydown', {
      key: 'Enter',
      cancelable: true,
    });
    component.handleKeydown(enter);
    expect(enter.defaultPrevented).toBe(true);
    expect(sent).toHaveBeenCalledWith('Prima domanda');
    expect(component.draft()).toBe('');
  });
});

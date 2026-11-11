import { TestBed } from '@angular/core/testing';
import { TranslocoTestingModule } from '@jsverse/transloco';
import { TestbedHarnessEnvironment } from '@angular/cdk/testing/testbed';
import { MatMenuHarness } from '@angular/material/menu/testing';
import { vi } from 'vitest';
import { ChatHeader } from './chat-header';

describe('ChatHeader scope menu', () => {
  beforeEach(() => {
    TestBed.configureTestingModule({
      imports: [
        ChatHeader,
        TranslocoTestingModule.forRoot({
          langs: {
            en: {
              chatRouting: {
                automatic: 'Automatic',
                newChat: 'Start a new chat',
              },
              collections: { independent: 'Independent documents' },
            },
          },
          translocoConfig: { defaultLang: 'en', availableLangs: ['en'] },
        }),
      ],
    });
  });

  it('offers automatic and explicit independent modes without a native select', async () => {
    const fixture = TestBed.createComponent(ChatHeader);
    const choose = vi.fn();
    fixture.componentInstance.scopeChange.subscribe(choose);
    fixture.detectChanges();
    const menu =
      await TestbedHarnessEnvironment.loader(fixture).getHarness(
        MatMenuHarness,
      );
    await menu.open();
    await menu.clickItem({ text: 'Independent documents' });
    expect(choose).toHaveBeenCalledWith({ mode: 'manual' });
    expect(fixture.nativeElement.querySelector('select')).toBeNull();
  });

  it('keeps persisted scope read-only and offers a new conversation', async () => {
    const fixture = TestBed.createComponent(ChatHeader);
    fixture.componentRef.setInput('immutable', true);
    fixture.componentRef.setInput('collectionName', 'Energy');
    const choose = vi.fn();
    const newChat = vi.fn();
    fixture.componentInstance.scopeChange.subscribe(choose);
    fixture.componentInstance.newChat.subscribe(newChat);
    fixture.detectChanges();
    const menu =
      await TestbedHarnessEnvironment.loader(fixture).getHarness(
        MatMenuHarness,
      );
    await menu.open();
    const items = await menu.getItems();
    expect(items).toHaveLength(1);
    await menu.clickItem({ text: 'Start a new chat' });
    expect(newChat).toHaveBeenCalledOnce();
    expect(choose).not.toHaveBeenCalled();
    expect(fixture.nativeElement.textContent).toContain('Energy');
  });
});

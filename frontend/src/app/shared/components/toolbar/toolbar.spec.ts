import { TestbedHarnessEnvironment } from '@angular/cdk/testing/testbed';
import { provideHttpClient, withInterceptors } from '@angular/common/http';
import {
  HttpTestingController,
  provideHttpClientTesting,
} from '@angular/common/http/testing';
import { signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { MatSelectHarness } from '@angular/material/select/testing';
import { Router } from '@angular/router';
import { TranslocoTestingModule } from '@jsverse/transloco';
import { REQUEST_LOCK_ID, requestLockInterceptor } from 'ngx-request-lock';
import { vi } from 'vitest';
import { provideApi, RetrievalMode } from '../../../api';
import { Auth } from '../../../core/auth/auth';
import { ShellService } from '../../../core/services/shell/shell';
import { Toolbar } from './toolbar';
import { Language } from '../../../core/i18n/language';

describe('Toolbar - amministrazione', () => {
  const user = signal<{ id: string } | null>({ id: 'operatore.test' });
  const logout = vi.fn<() => Promise<void>>();
  const navigateByUrl = vi.fn<() => Promise<boolean>>();

  beforeEach(() => {
    user.set({ id: 'operatore.test' });
    logout.mockReset().mockResolvedValue(undefined);
    navigateByUrl.mockReset().mockResolvedValue(true);

    TestBed.configureTestingModule({
      imports: [
        TranslocoTestingModule.forRoot({
          langs: {
            it: { administration: { retrievalMode: 'Modalità di ricerca' } },
          },
          translocoConfig: { defaultLang: 'it' },
          preloadLangs: true,
        }),
      ],
      providers: [
        {
          provide: Language,
          useValue: { language: signal('it'), toggle: vi.fn() },
        },
        provideHttpClient(withInterceptors([requestLockInterceptor])),
        provideHttpClientTesting(),
        provideApi({ basePath: '/api' }),
        {
          provide: Auth,
          useValue: { user, logout, isLoggingOut: signal(false) },
        },
        { provide: Router, useValue: { navigateByUrl } },
        { provide: ShellService, useValue: { isDrawerOpen: signal(true) } },
      ],
    });
  });

  async function openDialog(mode = RetrievalMode.Vector) {
    const fixture = TestBed.createComponent(Toolbar);
    await fixture.whenStable();

    const trigger = (
      fixture.nativeElement as HTMLElement
    ).querySelector<HTMLButtonElement>('.account-trigger');
    expect(trigger).not.toBeNull();
    expect(trigger?.textContent?.trim()).toBe('O');

    trigger?.click();
    TestBed.tick();
    const http = TestBed.inject(HttpTestingController);
    http.expectOne({ method: 'GET', url: '/api/agent-settings' }).flush({
      active_agent: 'langchain',
      retrieval_mode: mode,
    });
    await fixture.whenStable();

    const dialog = document.querySelector<HTMLElement>('[role="dialog"]')!;
    expect(dialog).not.toBeNull();
    expect(dialog.textContent).toContain('operatore.test');
    return { fixture, dialog, http };
  }

  it('carica e salva la scelta dell’agente dall’avatar', async () => {
    const { fixture, dialog, http } = await openDialog();
    const current = dialog.querySelector<HTMLInputElement>(
      'input[type="radio"][value="langchain"]',
    );
    expect(current?.checked).toBe(true);
    dialog.querySelector<HTMLInputElement>('input[value="langgraph"]')?.click();
    await fixture.whenStable();

    const save = Array.from(dialog.querySelectorAll('button')).find(
      (button) => button.textContent?.trim() === 'Salva',
    );
    expect(save?.disabled).toBe(false);
    save?.click();
    const request = http.expectOne({
      method: 'PUT',
      url: '/api/agent-settings',
    });
    expect(request.request.body).toEqual({ active_agent: 'langgraph' });
    request.flush({ active_agent: 'langgraph', retrieval_mode: 'vector' });
    await fixture.whenStable();
    http.verify();
    fixture.destroy();
  });

  it('esegue il logout dal pannello', async () => {
    const { fixture, dialog } = await openDialog();
    Array.from(dialog.querySelectorAll('button'))
      .find((button) => button.textContent?.trim().endsWith('Esci'))
      ?.click();
    await fixture.whenStable();
    expect(logout).toHaveBeenCalledOnce();
    expect(navigateByUrl).toHaveBeenCalledWith('/login');
    fixture.destroy();
  });

  it('salva la modalità di ricerca scelta nella select Material', async () => {
    const { fixture, dialog, http } = await openDialog(RetrievalMode.Graph);
    const loader = TestbedHarnessEnvironment.documentRootLoader(fixture);
    const select = await loader.getHarness(MatSelectHarness);

    expect(await select.getValueText()).toBe('GraphRAG');
    await select.clickOptions({ text: 'Hybrid GraphRAG' });
    http.expectNone({ method: 'PUT', url: '/api/agent-settings' });

    const save = Array.from(dialog.querySelectorAll('button')).find(
      (button) => button.textContent?.trim() === 'Salva',
    );
    expect(save?.disabled).toBe(false);
    save?.click();
    const request = http.expectOne({
      method: 'PUT',
      url: '/api/agent-settings',
    });
    expect(JSON.parse(request.request.serializeBody() as string)).toEqual({
      retrieval_mode: 'hybrid',
    });
    request.flush({ active_agent: 'langchain', retrieval_mode: 'hybrid' });
    await fixture.whenStable();

    http.verify();
    fixture.destroy();
  });

  it('blocca i salvataggi duplicati e consente di riprovare dopo un errore', async () => {
    const { fixture, dialog, http } = await openDialog();
    dialog.querySelector<HTMLInputElement>('input[value="langgraph"]')!.click();
    await fixture.whenStable();

    const save = Array.from(dialog.querySelectorAll('button')).find(
      (button) => button.textContent?.trim() === 'Salva',
    )!;
    save.click();
    save.click();

    const request = http.expectOne({
      method: 'PUT',
      url: '/api/agent-settings',
    });
    expect(request.request.context.get(REQUEST_LOCK_ID)).toBe(
      'agent-settings-save',
    );
    fixture.detectChanges();
    expect(save.disabled).toBe(true);
    expect(save.textContent).toContain('Salvataggio…');

    request.flush(null, { status: 500, statusText: 'Internal Server Error' });
    await fixture.whenStable();
    expect(dialog.querySelector('[role="alert"]')?.textContent).toContain(
      'Impossibile salvare la scelta',
    );
    expect(save.disabled).toBe(false);

    save.click();
    const retry = http.expectOne({ method: 'PUT', url: '/api/agent-settings' });
    expect(retry.request.body).toEqual(request.request.body);
    retry.flush({ active_agent: 'langgraph', retrieval_mode: 'vector' });
    await fixture.whenStable();
    http.verify();
    fixture.destroy();
  });
});

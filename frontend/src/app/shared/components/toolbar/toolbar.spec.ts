import { provideHttpClient } from '@angular/common/http';
import {
  HttpTestingController,
  provideHttpClientTesting,
} from '@angular/common/http/testing';
import { signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { Router } from '@angular/router';
import { vi } from 'vitest';
import { provideApi } from '../../../api';
import { Auth } from '../../../core/auth/auth';
import { ShellService } from '../../../core/services/shell/shell';
import { Toolbar } from './toolbar';

describe('Toolbar - amministrazione', () => {
  const user = signal<{ id: string } | null>({ id: 'operatore.test' });
  const logout = vi.fn<() => Promise<void>>();
  const navigateByUrl = vi.fn<() => Promise<boolean>>();

  beforeEach(() => {
    user.set({ id: 'operatore.test' });
    logout.mockReset().mockResolvedValue(undefined);
    navigateByUrl.mockReset().mockResolvedValue(true);

    TestBed.configureTestingModule({
      providers: [
        provideHttpClient(),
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

  async function openDialog() {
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
    request.flush({ active_agent: 'langgraph' });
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
});

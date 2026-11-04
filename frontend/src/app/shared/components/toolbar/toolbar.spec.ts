import { signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { Router } from '@angular/router';
import { vi } from 'vitest';
import { Auth } from '../../../core/auth/auth';
import { ShellService } from '../../../core/services/shell/shell';
import { Toolbar } from './toolbar';

describe('Toolbar - menu account', () => {
  const user = signal<{ id: string } | null>({ id: 'operatore.test' });
  const logout = vi.fn<() => Promise<void>>();
  const navigateByUrl = vi.fn<() => Promise<boolean>>();

  beforeEach(() => {
    user.set({ id: 'operatore.test' });
    logout.mockReset().mockResolvedValue(undefined);
    navigateByUrl.mockReset().mockResolvedValue(true);

    TestBed.configureTestingModule({
      providers: [
        { provide: Auth, useValue: { user, logout } },
        { provide: Router, useValue: { navigateByUrl } },
        { provide: ShellService, useValue: { isDrawerOpen: signal(true) } },
      ],
    });
  });

  it('mostra i dati reali dell’utente nel popup ancorato all’avatar', async () => {
    const fixture = TestBed.createComponent(Toolbar);
    await fixture.whenStable();

    const trigger = (fixture.nativeElement as HTMLElement).querySelector<HTMLButtonElement>(
      '.account-trigger',
    );
    expect(trigger).not.toBeNull();
    expect(trigger?.textContent?.trim()).toBe('O');

    trigger?.click();
    await fixture.whenStable();

    const menu = document.querySelector<HTMLElement>('.account-menu');
    expect(menu).not.toBeNull();
    expect(menu?.textContent).toContain('operatore.test');
    expect(menu?.textContent).toContain('Sessione attiva');
    expect(menu?.textContent).toContain('Accedi con un altro account');
    expect(menu?.textContent).toContain('Esci');

    fixture.destroy();
  });

  it('scollega la sessione prima di aprire il login per cambiare account', async () => {
    const fixture = TestBed.createComponent(Toolbar);
    await fixture.whenStable();
    (fixture.nativeElement as HTMLElement).querySelector<HTMLButtonElement>('.account-trigger')?.click();
    await fixture.whenStable();

    const action = [...document.querySelectorAll<HTMLButtonElement>(
      '.account-menu button[mat-menu-item]',
    )].find((button) => button.textContent?.includes('Accedi con un altro account'));
    expect(action).toBeDefined();

    action?.click();
    await fixture.whenStable();

    expect(logout).toHaveBeenCalledTimes(1);
    expect(navigateByUrl).toHaveBeenCalledWith('/login');
    fixture.destroy();
  });
});

import { TestBed } from '@angular/core/testing';
import { vi } from 'vitest';
import { provideRouter, Router } from '@angular/router';
import { Auth } from './auth';
import { authGuard } from './auth.guard';

describe('authGuard', () => {
  let auth: { restore: ReturnType<typeof vi.fn> };
  beforeEach(() => {
    auth = { restore: vi.fn() };
    TestBed.configureTestingModule({
      providers: [provideRouter([]), { provide: Auth, useValue: auth }],
    });
  });
  it('allows a valid server session', async () => {
    auth.restore.mockResolvedValue(true);
    const result = await TestBed.runInInjectionContext(() =>
      authGuard({} as never, { url: '/shell/chat' } as never),
    );
    expect(result).toBe(true);
  });
  it('redirects expired sessions to login with returnUrl', async () => {
    auth.restore.mockResolvedValue(false);
    const router = TestBed.inject(Router);
    const result = await TestBed.runInInjectionContext(() =>
      authGuard({} as never, { url: '/shell/chat?chat_id=123' } as never),
    );
    expect(
      router.serializeUrl(result as ReturnType<Router['createUrlTree']>),
    ).toBe('/login?returnUrl=%2Fshell%2Fchat%3Fchat_id%3D123');
  });
});

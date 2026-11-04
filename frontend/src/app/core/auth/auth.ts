import { computed, inject, Service, signal } from '@angular/core';
import { createRequestLockContext, RequestLockService } from 'ngx-request-lock';
import { firstValueFrom } from 'rxjs';
import { AuthService, AuthUserResponse, LoginRequest } from '../../api';

const LOGIN_LOCK_ID = 'auth-login';
const LOGOUT_LOCK_ID = 'auth-logout';

@Service()
export class Auth {
  private readonly api = inject(AuthService);
  private readonly requestLocks = inject(RequestLockService);
  private readonly currentUser = signal<AuthUserResponse | null>(null);
  private verification: Promise<boolean> | null = null;

  readonly user = this.currentUser.asReadonly();
  readonly isAuthenticated = computed(() => this.currentUser() !== null);
  readonly isLoggingIn = this.requestLocks.isPending(LOGIN_LOCK_ID);
  readonly isLoggingOut = this.requestLocks.isPending(LOGOUT_LOCK_ID);

  async restore(): Promise<boolean> {
    if (this.currentUser()) return true;
    if (this.verification) return this.verification;
    this.verification = (async () => {
      try {
        const user = await firstValueFrom(this.api.meAuthMeGet());
        this.currentUser.set(user);
        return true;
      } catch {
        this.currentUser.set(null);
        return false;
      }
    })();
    try {
      return await this.verification;
    } finally {
      this.verification = null;
    }
  }

  async login(username: string, password: string): Promise<void> {
    const user = await firstValueFrom(
      this.api.loginAuthLoginPost(
        { username, password } satisfies LoginRequest,
        'body',
        false,
        {
          context: createRequestLockContext(LOGIN_LOCK_ID),
        },
      ),
    );
    this.currentUser.set(user);
  }

  expire(): void {
    this.currentUser.set(null);
  }

  async logout(): Promise<void> {
    try {
      await firstValueFrom(
        this.api.logoutAuthLogoutPost('body', false, {
          context: createRequestLockContext(LOGOUT_LOCK_ID),
        }),
      );
    } finally {
      this.expire();
    }
  }
}

import { computed, inject, Service, signal } from '@angular/core';
import { firstValueFrom } from 'rxjs';
import { AuthService, AuthUserResponse, LoginRequest } from '../../api';

@Service()
export class Auth {
  private readonly api = inject(AuthService);
  private readonly currentUser = signal<AuthUserResponse | null>(null);
  private verification: Promise<boolean> | null = null;

  readonly user = this.currentUser.asReadonly();
  readonly isAuthenticated = computed(() => this.currentUser() !== null);

  async restore(): Promise<boolean> {
    if (this.currentUser()) return true;
    if (this.verification) return this.verification;
    this.verification = (async () => {
      try {
        const user = await firstValueFrom(
          this.api.meAuthMeGet(),
        );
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
      this.api.loginAuthLoginPost({ username, password } satisfies LoginRequest),
    );
    this.currentUser.set(user);
  }

  expire(): void {
    this.currentUser.set(null);
  }

  async logout(): Promise<void> {
    try {
      await firstValueFrom(
        this.api.logoutAuthLogoutPost(),
      );
    } finally {
      this.expire();
    }
  }
}

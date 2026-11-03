import { computed, inject, Service, signal } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { firstValueFrom } from 'rxjs';
import { Configuration } from '../../api';

export interface AuthUser {
  id: string;
}

@Service()
export class Auth {
  private readonly http = inject(HttpClient);
  private readonly api = inject(Configuration);
  private readonly currentUser = signal<AuthUser | null>(null);
  private verification: Promise<boolean> | null = null;

  readonly user = this.currentUser.asReadonly();
  readonly isAuthenticated = computed(() => this.currentUser() !== null);

  async restore(): Promise<boolean> {
    if (this.currentUser()) return true;
    if (this.verification) return this.verification;
    this.verification = (async () => {
      try {
        const user = await firstValueFrom(
          this.http.get<AuthUser>(`${this.api.basePath}/auth/me`, {
            withCredentials: true,
          }),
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
      this.http.post<AuthUser>(
        `${this.api.basePath}/auth/login`,
        { username, password },
        { withCredentials: true },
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
        this.http.post<void>(
          `${this.api.basePath}/auth/logout`,
          {},
          { withCredentials: true },
        ),
      );
    } finally {
      this.expire();
    }
  }
}

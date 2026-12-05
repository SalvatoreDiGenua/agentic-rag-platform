import { Component, computed, inject, signal } from '@angular/core';
import { ActivatedRoute, Router } from '@angular/router';
import { FormControl, ReactiveFormsModule, Validators } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { MatProgressSpinnerModule } from '@angular/material/progress-spinner';
import { TranslocoPipe, TranslocoService } from '@jsverse/transloco';
import { Auth } from '../../core/auth/auth';

@Component({
  selector: 'app-login',
  templateUrl: './login.html',
  styleUrl: './login.scss',
  imports: [
    ReactiveFormsModule,
    MatButtonModule,
    MatFormFieldModule,
    MatInputModule,
    MatProgressSpinnerModule,
    TranslocoPipe,
  ],
})
export class Login {
  private readonly auth = inject(Auth);
  private readonly router = inject(Router);
  private readonly route = inject(ActivatedRoute);
  private readonly transloco = inject(TranslocoService);

  private readonly redirecting = signal(false);
  readonly loading = computed(
    () => this.auth.isLoggingIn() || this.redirecting(),
  );
  readonly loginError = signal('');
  readonly usernameControl = new FormControl('', {
    nonNullable: true,
    validators: [Validators.required, Validators.maxLength(100)],
  });
  readonly passwordControl = new FormControl('', {
    nonNullable: true,
    validators: [Validators.required],
  });

  async login(): Promise<void> {
    if (
      this.loading() ||
      this.usernameControl.invalid ||
      this.passwordControl.invalid
    ) {
      this.usernameControl.markAsTouched();
      this.passwordControl.markAsTouched();
      return;
    }
    this.loginError.set('');
    try {
      await this.auth.login(
        this.usernameControl.value,
        this.passwordControl.value,
      );
      const candidate = this.route.snapshot.queryParamMap.get('returnUrl');
      const safeReturn =
        candidate?.startsWith('/') &&
        !candidate.startsWith('//') &&
        !candidate.startsWith('/\\')
          ? candidate
          : '/shell/chat';
      this.redirecting.set(true);
      await this.router.navigateByUrl(safeReturn);
    } catch {
      this.loginError.set(this.transloco.translate('login.invalidCredentials'));
    } finally {
      this.passwordControl.reset();
      this.redirecting.set(false);
    }
  }
}

import { Component, inject, signal } from '@angular/core';
import { ActivatedRoute, Router } from '@angular/router';
import { FormControl, ReactiveFormsModule, Validators } from '@angular/forms';
import { MatButtonModule } from '@angular/material/button';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { MatProgressSpinnerModule } from '@angular/material/progress-spinner';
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
  ],
})
export class Login {
  private readonly auth = inject(Auth);
  private readonly router = inject(Router);
  private readonly route = inject(ActivatedRoute);

  readonly loading = signal(false);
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
    this.loading.set(true);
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
      await this.router.navigateByUrl(safeReturn);
    } catch {
      this.loginError.set('Credenziali non valide o servizio non disponibile.');
    } finally {
      this.passwordControl.reset();
      this.loading.set(false);
    }
  }
}

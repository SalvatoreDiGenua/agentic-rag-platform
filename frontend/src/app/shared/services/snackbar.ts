import { inject, Service } from '@angular/core';
import { MatSnackBar } from '@angular/material/snack-bar';
import { Snackbar } from '../components/snackbar/snackbar';
import { SnackbarType, SnackbarData } from '../models/snackbar';
import { TranslocoService } from '@jsverse/transloco';

@Service()
export class SnackbarService {
  private readonly snackBar = inject(MatSnackBar);
  private readonly transloco = inject(TranslocoService);

  open(
    type: SnackbarType,
    message: string,
    title?: string,
    duration = 4000,
  ): void {
    const data: SnackbarData = {
      type,
      message,
      title,
    };

    this.snackBar.dismiss();

    this.snackBar.openFromComponent(Snackbar, {
      data,
      duration,
      horizontalPosition: 'right',
      verticalPosition: 'bottom',
      panelClass: ['app-snackbar-panel'],
    });
  }

  success(message: string, title?: string): void {
    this.open(
      'success',
      message,
      title ?? this.transloco.translate('common.operationCompleted'),
    );
  }

  error(message: string, title?: string): void {
    this.open(
      'error',
      message,
      title ?? this.transloco.translate('common.error'),
      6000,
    );
  }

  warning(message: string, title?: string): void {
    this.open(
      'warning',
      message,
      title ?? this.transloco.translate('common.attention'),
    );
  }

  info(message: string, title?: string): void {
    this.open(
      'info',
      message,
      title ?? this.transloco.translate('common.information'),
    );
  }
}

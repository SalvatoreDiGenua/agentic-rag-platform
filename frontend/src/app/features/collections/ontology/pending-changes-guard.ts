import { Component } from '@angular/core';
import { CanDeactivateFn } from '@angular/router';
import { MatDialogModule } from '@angular/material/dialog';
import { MatButtonModule } from '@angular/material/button';
import { TranslocoPipe } from '@jsverse/transloco';

export const pendingChangesGuard: CanDeactivateFn<{
  confirmPendingChanges(): Promise<boolean>;
}> = (component) => component.confirmPendingChanges();

@Component({
  imports: [MatDialogModule, MatButtonModule, TranslocoPipe],
  template: `
    <h2 mat-dialog-title>{{ 'collections.unsavedTitle' | transloco }}</h2>
    <mat-dialog-content>{{
      'collections.unsavedHint' | transloco
    }}</mat-dialog-content>
    <mat-dialog-actions align="end">
      <button mat-button [mat-dialog-close]="'stay'" cdkFocusInitial>
        {{ 'collections.stay' | transloco }}
      </button>
      <button mat-button [mat-dialog-close]="'discard'">
        {{ 'collections.discard' | transloco }}
      </button>
      <button mat-flat-button [mat-dialog-close]="'save'">
        {{ 'collections.saveDraft' | transloco }}
      </button>
    </mat-dialog-actions>
  `,
})
export class PendingChangesDialog {}

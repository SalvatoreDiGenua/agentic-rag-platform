import { Component, inject } from '@angular/core';
import { MatToolbarModule } from '@angular/material/toolbar';
import { MatIconModule } from '@angular/material/icon';
import { MatButtonModule } from '@angular/material/button';
import { MatDialog, MatDialogModule } from '@angular/material/dialog';

import { Auth } from '../../../core/auth/auth';
import { ShellService } from '../../../core/services/shell/shell';
import { AdministrationDialog } from '../administration-dialog/administration-dialog';
import { Avatar } from '../avatar/avatar';
import { Language } from '../../../core/i18n/language';

@Component({
  selector: 'app-toolbar',
  templateUrl: './toolbar.html',
  styleUrl: './toolbar.scss',
  imports: [
    MatToolbarModule,
    MatButtonModule,
    MatIconModule,
    MatDialogModule,
    Avatar,
  ],
})
export class Toolbar {
  protected readonly auth = inject(Auth);
  protected readonly language = inject(Language);

  private readonly dialog = inject(MatDialog);
  private readonly shellService = inject(ShellService);

  public toggleShellDrawer(): void {
    this.shellService.isDrawerOpen.update((x) => !x);
  }

  protected openAdministration(): void {
    this.dialog.open(AdministrationDialog, {
      width: '440px',
      maxWidth: 'calc(100vw - 2rem)',
      height: '350px',
      autoFocus: 'first-heading',
    });
  }
}

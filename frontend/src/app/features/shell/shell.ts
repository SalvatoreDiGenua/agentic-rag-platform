import { BreakpointObserver } from '@angular/cdk/layout';
import { Component, inject, linkedSignal } from '@angular/core';
import { toSignal } from '@angular/core/rxjs-interop';
import { MatCardModule } from '@angular/material/card';
import { MatSidenavModule } from '@angular/material/sidenav';
import { RouterOutlet } from '@angular/router';
import { map } from 'rxjs';
import { TranslocoPipe } from '@jsverse/transloco';
import { Language } from '../../core/i18n/language';
import { ChatHistory } from './components/chat-history/chat-history';
import { Menu } from './components/menu/menu';
import { Toolbar } from './components/toolbar/toolbar';

@Component({
  selector: 'app-shell',
  templateUrl: './shell.html',
  styleUrl: './shell.scss',
  imports: [
    TranslocoPipe,
    RouterOutlet,
    MatSidenavModule,
    Toolbar,
    Menu,
    MatCardModule,
    ChatHistory,
  ],
})
export class Shell {
  protected readonly compact = toSignal(
    inject(BreakpointObserver)
      .observe('(max-width: 599px)')
      .pipe(map(({ matches }) => matches)),
    { initialValue: false },
  );
  protected readonly drawerOpen = linkedSignal(() => !this.compact());

  constructor() {
    inject(Language);
  }
}

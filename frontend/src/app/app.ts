import { Component } from '@angular/core';
import { RouterOutlet } from '@angular/router';
import { TranslocoPipe } from '@jsverse/transloco';

@Component({
  selector: 'app-root',
  imports: [RouterOutlet, TranslocoPipe],
  template: `
    <a class="skip-link" href="#main-content">
      {{ 'common.skipToContent' | transloco }}
    </a>
    <router-outlet />
  `,
  styles: `
    :host {
      flex: 1 1 auto;
      height: 100%;
      display: flex;
      flex-direction: column;
    }

    .skip-link {
      position: fixed;
      top: 0.75rem;
      left: 0.75rem;
      z-index: 1000;
      transform: translateY(-200%);
      border-radius: 0.5rem;
      background: var(--sys-on-background);
      color: white;
      padding: 0.75rem 1rem;
      font-weight: 600;
    }

    .skip-link:focus-visible {
      transform: translateY(0);
      outline: 3px solid var(--sys-primary);
      outline-offset: 2px;
    }
  `,
})
export class App {}

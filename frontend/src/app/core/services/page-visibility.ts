import { DOCUMENT } from '@angular/common';
import { inject, Service } from '@angular/core';
import { toSignal } from '@angular/core/rxjs-interop';
import { distinctUntilChanged, fromEvent, map } from 'rxjs';

@Service()
export class PageVisibility {
  private readonly document = inject(DOCUMENT);
  readonly visible = toSignal(
    fromEvent(this.document, 'visibilitychange').pipe(
      map(() => this.document.visibilityState !== 'hidden'),
      distinctUntilChanged(),
    ),
    { initialValue: this.document.visibilityState !== 'hidden' },
  );
}

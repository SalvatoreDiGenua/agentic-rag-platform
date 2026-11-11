import { Component, computed, inject, input, signal } from '@angular/core';
import { rxResource } from '@angular/core/rxjs-interop';
import { MatButtonModule } from '@angular/material/button';
import { createRequestLockContext, RequestLockService } from 'ngx-request-lock';
import { EMPTY, expand, firstValueFrom, switchMap, timer } from 'rxjs';
import { GraphIndexStatusStatusEnum, KnowledgeGraphService } from '../../api';
import { SnackbarService } from '../../shared/services/snackbar';

const POLL_INTERVAL_MS = 5_000;
const Status = GraphIndexStatusStatusEnum;

@Component({
  selector: 'app-document-graph-status',
  imports: [MatButtonModule],
  template: `
    <div class="gap-1 py-1 flex flex-wrap items-center">
      <span
        class="px-2.5 py-1 text-xs font-medium inline-flex rounded-full border border-border bg-background whitespace-nowrap"
        [class.text-error]="failed()"
        aria-live="polite"
      >
        {{ label() }}
      </span>
      @if (failed()) {
        <button
          matButton
          type="button"
          [attr.aria-label]="
            'Riprova indicizzazione GraphRAG di ' + documentName()
          "
          [disabled]="retryPending()"
          (click)="retry()"
        >
          {{ retryPending() ? 'Avvio…' : 'Riprova' }}
        </button>
      }
    </div>
  `,
})
export class DocumentGraphStatus {
  readonly documentId = input.required<string>();
  readonly documentName = input.required<string>();

  private readonly api = inject(KnowledgeGraphService);
  private readonly snackbar = inject(SnackbarService);
  private readonly locks = inject(RequestLockService);
  private readonly retryVersion = signal(0);
  private readonly lockId = computed(
    () => `reindex-document:${this.documentId()}`,
  );
  protected readonly retryPending = computed(() =>
    this.locks.isPending(this.lockId())(),
  );

  private readonly statusResource = rxResource({
    params: () => ({
      documentId: this.documentId(),
      retry: this.retryVersion(),
    }),
    stream: ({ params }) => {
      const load = () =>
        this.api.graphIndexStatusKnowledgeGraphDocumentsDocumentIdGet(
          params.documentId,
        );
      const poll = () => timer(POLL_INTERVAL_MS).pipe(switchMap(load));
      // The 202 response can arrive before the backend records the new attempt.
      return (params.retry ? poll() : load()).pipe(
        expand(({ status }, pollIndex) =>
          status === Status.Indexing ||
          (status === Status.NotIndexed && pollIndex < 2)
            ? poll()
            : EMPTY,
        ),
      );
    },
  });

  private readonly status = computed(() =>
    this.statusResource.hasValue()
      ? this.statusResource.value().status
      : undefined,
  );
  protected readonly failed = computed(() => this.status() === Status.Failed);
  protected readonly label = computed(() => {
    if (this.statusResource.isLoading()) {
      return this.retryVersion()
        ? 'Avvio indicizzazione…'
        : 'Caricamento stato…';
    }
    switch (this.status()) {
      case Status.NotIndexed:
        return 'Da indicizzare';
      case Status.Indexing:
        return 'Indicizzazione in corso';
      case Status.Ready:
        return 'Indicizzato';
      case Status.Failed:
        return 'Indicizzazione fallita';
      case Status.Stale:
        return 'Da reindicizzare';
      default:
        return 'Stato non disponibile';
    }
  });

  protected async retry(): Promise<void> {
    if (
      !this.failed() ||
      this.statusResource.isLoading() ||
      this.retryPending()
    )
      return;

    try {
      await firstValueFrom(
        this.api.reindexDocumentKnowledgeGraphDocumentsDocumentIdReindexPost(
          this.documentId(),
          'body',
          false,
          { context: createRequestLockContext(this.lockId()) },
        ),
      );
      this.retryVersion.update((version) => version + 1);
    } catch {
      this.snackbar.error('Impossibile avviare la reindicizzazione.');
    }
  }
}

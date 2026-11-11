import { TranslocoPipe, TranslocoService } from '@jsverse/transloco';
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
  imports: [MatButtonModule, TranslocoPipe],
  template: `
    <div class="gap-1 py-1 flex flex-wrap items-center">
      <span
        class="px-2.5 py-1 text-xs font-medium inline-flex rounded-full border border-border bg-background whitespace-nowrap"
        [class.text-error]="failed()"
        aria-live="polite"
      >
        {{ label() | transloco }}
      </span>
      @if (failed()) {
        <button
          matButton
          type="button"
          [attr.aria-label]="
            'documents.graph.retryNamed' | transloco: { name: documentName() }
          "
          [disabled]="retryPending()"
          (click)="retry()"
        >
          {{
            (retryPending() ? 'documents.graph.starting' : 'collections.retry')
              | transloco
          }}
        </button>
      }
    </div>
  `,
})
export class DocumentGraphStatus {
  readonly documentId = input.required<string>();
  readonly collectionId = input<string>();
  readonly documentName = input.required<string>();

  private readonly api = inject(KnowledgeGraphService);
  private readonly snackbar = inject(SnackbarService);
  private readonly t = inject(TranslocoService);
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
      collectionId: this.collectionId(),
      retry: this.retryVersion(),
    }),
    stream: ({ params }) => {
      const load = () =>
        this.api.graphIndexStatusKnowledgeGraphDocumentsDocumentIdGet(
          params.documentId,
          params.collectionId,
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
        ? 'documents.graph.starting'
        : 'documents.graph.loading';
    }
    switch (this.status()) {
      case Status.NotIndexed:
        return 'documents.graph.notIndexed';
      case Status.Indexing:
        return 'documents.graph.indexing';
      case Status.Ready:
        return 'documents.graph.ready';
      case Status.Failed:
        return 'documents.graph.failed';
      case Status.Stale:
        return 'documents.graph.stale';
      default:
        return 'documents.graph.unavailable';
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
          this.collectionId(),
          'body',
          false,
          { context: createRequestLockContext(this.lockId()) },
        ),
      );
      this.retryVersion.update((version) => version + 1);
    } catch {
      this.snackbar.error(this.t.translate('documents.graph.retryError'));
    }
  }
}

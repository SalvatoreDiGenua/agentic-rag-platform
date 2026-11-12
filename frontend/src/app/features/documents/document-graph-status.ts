import { TranslocoPipe, TranslocoService } from '@jsverse/transloco';
import {
  Component,
  computed,
  effect,
  inject,
  input,
  signal,
} from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { createRequestLockContext, RequestLockService } from 'ngx-request-lock';
import { firstValueFrom, Subject, Subscription } from 'rxjs';
import { GraphIndexStatus, KnowledgeGraphService } from '../../api';
import { SnackbarService } from '../../shared/services/snackbar';
import { PageVisibility } from '../../core/services/page-visibility';

@Component({
  selector: 'app-document-graph-status',
  imports: [MatButtonModule, MatProgressBarModule, TranslocoPipe],
  template: `
    <div class="gap-1 py-1 flex flex-col items-start">
      <span
        class="px-2.5 py-1 text-xs font-medium inline-flex rounded-full border border-border bg-background whitespace-nowrap"
        [class.text-error]="status()?.status === 'failed'"
        aria-live="polite"
        >{{ label() | transloco }}</span
      >
      @if (status(); as value) {
        @if (value.status === 'queued' || value.status === 'indexing') {
          <p class="text-xs text-muted">
            {{ 'documents.graph.extraction' | transloco }}
            @if (
              value.total_chunks !== null && value.total_chunks !== undefined
            ) {
              {{ value.completed_chunks ?? 0 }} / {{ value.total_chunks }}
            }
          </p>
          <mat-progress-bar
            class="w-full"
            [mode]="progress() === null ? 'indeterminate' : 'determinate'"
            [value]="progress() ?? 0"
            [attr.aria-label]="'documents.graph.extraction' | transloco"
          />
          <p class="text-xs text-muted">
            {{ 'documents.graph.publicationHint' | transloco }}
          </p>
        }
        @if (
          value.elapsed_seconds !== null && value.elapsed_seconds !== undefined
        ) {
          <p class="text-xs text-muted">
            {{
              'documents.graph.elapsed'
                | transloco: { seconds: value.elapsed_seconds }
            }}
          </p>
        }
        @if (value.snapshot_available && value.status !== 'ready') {
          <p class="text-xs text-muted">
            {{ 'documents.graph.snapshotAvailable' | transloco }}
          </p>
        }
        @if (value.error) {
          <p class="text-xs text-error">{{ value.error }}</p>
        }
        @if (canReindex()) {
          <p class="text-xs text-muted">
            {{ 'documents.graph.collectionScope' | transloco }}
          </p>
          <button
            mat-button
            type="button"
            [attr.aria-label]="
              'documents.graph.retryNamed' | transloco: { name: documentName() }
            "
            [disabled]="retryPending() || awaitingAttempt()"
            (click)="retry()"
          >
            {{
              (retryPending() || awaitingAttempt()
                ? 'documents.graph.starting'
                : 'documents.graph.retryCollection'
              ) | transloco
            }}
          </button>
        }
      }
      @if (fetchError()) {
        <p class="text-xs text-error" role="status">
          {{ 'documents.graph.refreshError' | transloco }}
        </p>
      }
      <button
        mat-button
        type="button"
        (click)="refresh()"
        [attr.aria-label]="
          'documents.graph.refreshNamed' | transloco: { name: documentName() }
        "
      >
        {{ 'documents.graph.refresh' | transloco }}
      </button>
    </div>
  `,
})
export class DocumentGraphStatus {
  readonly active = input(true);
  private readonly visibility = inject(PageVisibility);
  readonly documentId = input.required<string>();
  readonly collectionId = input<string>();
  readonly documentName = input.required<string>();
  readonly refreshKey = input<string>();
  private readonly api = inject(KnowledgeGraphService);
  private readonly snackbar = inject(SnackbarService);
  private readonly t = inject(TranslocoService);
  private readonly locks = inject(RequestLockService);
  private readonly refreshes = new Subject<void>();
  protected readonly status = signal<GraphIndexStatus | null>(null);
  protected readonly fetchError = signal(false);
  protected readonly awaitingAttempt = signal(false);
  private acceptedAfterAttempt: string | null | undefined;
  private readonly lockId = computed(
    () => `reindex-document:${this.documentId()}`,
  );
  protected readonly retryPending = computed(() =>
    this.locks.isPending(this.lockId())(),
  );
  protected readonly canReindex = computed(() => {
    const value = this.status();
    return (
      !!this.collectionId() &&
      !!value?.can_reindex &&
      value.reindex_scope === 'collection' &&
      ['failed', 'stale', 'not_indexed'].includes(value.status)
    );
  });
  protected readonly progress = computed(() => {
    const value = this.status();
    return value?.total_chunks
      ? Math.min(
          100,
          Math.floor(
            ((value.completed_chunks ?? 0) / value.total_chunks) * 100,
          ),
        )
      : null;
  });
  protected readonly label = computed(() =>
    this.awaitingAttempt()
      ? 'documents.graph.starting'
      : ({
          not_indexed: 'documents.graph.notIndexed',
          queued: 'documents.graph.queued',
          indexing: 'documents.graph.indexing',
          ready: 'documents.graph.ready',
          failed: 'documents.graph.failed',
          stale: 'documents.graph.stale',
          '': this.fetchError()
            ? 'documents.graph.unavailable'
            : 'documents.graph.loading',
        }[this.status()?.status ?? ''] ??
        (this.fetchError()
          ? 'documents.graph.unavailable'
          : 'documents.graph.loading')),
  );

  constructor() {
    effect(() => {
      this.documentId();
      this.collectionId();
      this.refreshKey();
      this.status.set(null);
      this.awaitingAttempt.set(false);
      this.fetchError.set(false);
    });
    effect((cleanup) => {
      const id = this.documentId(),
        scope = this.collectionId();
      this.refreshKey();
      if (!this.active() || !this.visibility.visible()) return;
      let request: Subscription | undefined;
      let timeout: ReturnType<typeof setTimeout> | undefined;
      const load = () => {
        clearTimeout(timeout);
        request?.unsubscribe();
        request = this.api
          .graphIndexStatusKnowledgeGraphDocumentsDocumentIdGet(id, scope)
          .subscribe({
            next: (value) => {
              this.fetchError.set(false);
              if (
                !this.awaitingAttempt() ||
                value.attempt_id !== this.acceptedAfterAttempt
              ) {
                this.awaitingAttempt.set(false);
                this.status.set(value);
              }
              const active =
                this.awaitingAttempt() ||
                ['queued', 'indexing', 'stale', 'not_indexed'].includes(
                  value.status,
                );
              timeout = setTimeout(load, active ? 5000 : 30000);
            },
            error: () => {
              this.fetchError.set(true);
              timeout = setTimeout(load, 5000);
            },
          });
      };
      const refresh = this.refreshes.subscribe(load);
      load();
      cleanup(() => {
        clearTimeout(timeout);
        request?.unsubscribe();
        refresh.unsubscribe();
      });
    });
  }

  refresh(): void {
    this.refreshes.next();
  }

  protected async retry(): Promise<void> {
    if (!this.canReindex() || this.retryPending() || this.awaitingAttempt())
      return;
    const id = this.documentId(),
      scope = this.collectionId(),
      oldAttempt = this.status()?.attempt_id;
    try {
      await firstValueFrom(
        this.api.reindexDocumentKnowledgeGraphDocumentsDocumentIdReindexPost(
          id,
          false,
          scope,
          'body',
          false,
          { context: createRequestLockContext(this.lockId()) },
        ),
      );
      if (id !== this.documentId() || scope !== this.collectionId()) return;
      this.acceptedAfterAttempt = oldAttempt;
      this.awaitingAttempt.set(true);
      this.refresh();
    } catch {
      this.snackbar.error(this.t.translate('documents.graph.retryError'));
    }
  }
}

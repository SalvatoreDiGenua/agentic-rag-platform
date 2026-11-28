import { NgTemplateOutlet } from '@angular/common';
import { ChatHistoryStore } from '../../shared/services/chat-history-store';
import {
  Component,
  computed,
  DestroyRef,
  effect,
  inject,
  input,
  linkedSignal,
  signal,
  viewChild,
} from '@angular/core';
import { rxResource } from '@angular/core/rxjs-interop';
import { FormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { Router, RouterLink } from '@angular/router';
import { MatButtonModule } from '@angular/material/button';
import { MatIconModule } from '@angular/material/icon';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { MatTabsModule } from '@angular/material/tabs';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { MatDialog } from '@angular/material/dialog';
import { TranslocoPipe, TranslocoService } from '@jsverse/transloco';
import { createRequestLockContext, RequestLockService } from 'ngx-request-lock';
import { firstValueFrom, Observable } from 'rxjs';
import { Collection, CollectionsService, OntologySchema } from '../../api';
import { SnackbarService } from '../../shared/services/snackbar';
import { getApiErrorMessage } from '../../core/services/api-error/api-error-message';
import { Documents } from '../documents/documents';
import { OntologyEditor } from './ontology/ontology-editor';
import { splitKeywords } from './collection-keywords';
import { PendingChangesDialog } from './ontology/pending-changes-guard';
import { KnowledgeMapDialog } from './knowledge-map/knowledge-map-dialog';

const COLLECTION_ACTION = 'collections-action';
const NAME_LENGTH = Validators.maxLength(200);
const REQUIRED_NAME = [Validators.required, NAME_LENGTH];
const ACTIVE_JOB_STATUSES = new Set([
  'pending',
  'queued',
  'running',
  'generating',
  'indexing',
  'processing',
]);

@Component({
  selector: 'app-collections',
  imports: [
    NgTemplateOutlet,
    ReactiveFormsModule,
    RouterLink,
    MatButtonModule,
    MatIconModule,
    MatFormFieldModule,
    MatInputModule,
    MatTabsModule,
    MatProgressBarModule,
    TranslocoPipe,
    Documents,
    OntologyEditor,
  ],
  templateUrl: './collections.html',
  styles:
    ':host { display: flex; flex: 1; min-height: 0; flex-direction: column; }',
})
export class Collections {
  readonly selectedTab = signal(0);
  readonly editor = viewChild(OntologyEditor);
  private readonly dialog = inject(MatDialog);
  private discardDecision: Promise<boolean> | undefined;
  readonly collection_id = input<string>();
  private readonly api = inject(CollectionsService);
  private readonly router = inject(Router);
  private readonly t = inject(TranslocoService);
  private readonly snackbar = inject(SnackbarService);
  private readonly fb = inject(FormBuilder).nonNullable;
  private readonly locks = inject(RequestLockService);
  readonly pending = this.locks.isPending(COLLECTION_ACTION);
  private metadataCollectionId = '';
  readonly creating = signal(false);
  readonly actionError = signal('');
  readonly history = inject(ChatHistoryStore);
  readonly form = this.fb.group({
    name: ['', REQUIRED_NAME],
    description: [''],
    keywords: [''],
  });
  readonly list = rxResource({
    params: () => (this.collection_id() ? undefined : {}),
    stream: () => this.api.listCollectionsCollectionsGet(),
  });
  readonly detail = rxResource({
    params: () =>
      this.collection_id() ? { id: this.collection_id()! } : undefined,
    stream: ({ params }) =>
      this.api.getCollectionCollectionsCollectionIdGet(params.id),
  });
  readonly ontologies = rxResource({
    params: () =>
      this.collection_id() ? { id: this.collection_id()! } : undefined,
    stream: ({ params }) =>
      this.api.listOntologiesCollectionsCollectionIdOntologiesGet(params.id),
  });
  readonly collection = computed(() =>
    this.detail.hasValue() ? this.detail.value() : undefined,
  );
  private readonly versions = computed(() =>
    this.ontologies.hasValue() ? this.ontologies.value() : [],
  );
  private readonly selectedVersion = linkedSignal({
    source: this.versions,
    computation: (versions, previous): string =>
      versions.find(({ id }) => id === previous?.value)?.id ??
      versions[0]?.id ??
      previous?.value ??
      '',
  });
  readonly ontology = computed(() => {
    const versions = this.versions();
    return (
      versions.find(({ id }) => id === this.selectedVersion()) ?? versions[0]
    );
  });

  constructor() {
    effect(() => this.history.collectionId.set(this.collection_id()));
    effect(() => {
      const value = this.collection();
      if (
        value &&
        (this.metadataCollectionId !== value.id || !this.form.dirty)
      ) {
        this.metadataCollectionId = value.id;
        this.form.controls.name.setValidators(REQUIRED_NAME);
        this.form.reset({
          name: value.name,
          description: value.description ?? '',
          keywords: (value.keywords ?? []).join(', '),
        });
      }
    });
    const timer = setInterval(() => {
      const value = this.collection();
      if (
        value &&
        [
          value.metadata_status,
          value.ontology_status,
          value.reindex_status,
        ].some((status) => ACTIVE_JOB_STATUSES.has(status))
      ) {
        this.detail.reload();
        this.ontologies.reload();
      }
    }, 5000);
    inject(DestroyRef).onDestroy(() => clearInterval(timer));
  }

  startCreate(): void {
    this.form.reset();
    this.form.controls.name.setValidators(NAME_LENGTH);
    this.form.controls.name.updateValueAndValidity();
    this.creating.set(true);
    this.actionError.set('');
  }
  openKnowledgeMap(): void {
    const collection = this.collection();
    if (!collection) return;
    this.dialog.open(KnowledgeMapDialog, {
      data: Object.freeze({
        collectionId: collection.id,
        collectionName: collection.name,
      }),
      width: '1440px',
      maxWidth: '96vw',
      maxHeight: '96dvh',
      panelClass: 'knowledge-map-dialog-panel',
      autoFocus: 'first-tabbable',
      restoreFocus: true,
    });
  }
  async saveMetadata(): Promise<void> {
    if (this.form.invalid || this.pending()) {
      this.form.markAllAsTouched();
      return;
    }
    const value = this.form.getRawValue();
    const id = this.collection_id();
    const current = this.collection();
    const name = value.name.trim();
    const keywords = splitKeywords(value.keywords);
    const body =
      id && current
        ? {
            ...(name !== current.name ? { name } : {}),
            ...(value.description !== (current.description ?? '')
              ? { description: value.description }
              : {}),
            ...(JSON.stringify(keywords) !== JSON.stringify(current.keywords)
              ? { keywords }
              : {}),
          }
        : {
            ...(name ? { name } : {}),
            description: value.description,
            keywords,
          };
    const result = await this.run(() =>
      id
        ? this.api.updateCollectionCollectionsCollectionIdPatch(
            id,
            body,
            'body',
            false,
            this.options(),
          )
        : this.api.createCollectionCollectionsPost(
            body,
            'body',
            false,
            this.options(),
          ),
    );
    if (result) {
      this.form.markAsPristine();
      this.creating.set(false);
      if (!id) await this.router.navigate(['/shell/collections', result.id]);
    }
  }

  async remove(value: Collection): Promise<void> {
    if (
      !confirm(
        this.t.translate('collections.confirmDelete', { name: value.name }),
      )
    )
      return;
    const result = await this.run(
      () =>
        this.api.deleteCollectionCollectionsCollectionIdDelete(
          value.id,
          'body',
          false,
          this.options(),
        ),
      false,
    );
    if (result !== undefined && this.collection_id()) {
      await this.router.navigate(['/shell/collections']);
      this.history.refresh();
    } else if (result !== undefined) this.list.reload();
  }

  regenerate(): void {
    const id = this.collection_id();
    if (id)
      void this.run(() =>
        this.api.regenerateMetadataCollectionsCollectionIdMetadataRegeneratePost(
          id,
          'body',
          false,
          this.options(),
        ),
      );
  }
  propose(): void {
    const id = this.collection_id();
    if (id)
      void this.run(() =>
        this.api.proposeOntologyCollectionsCollectionIdOntologiesProposePost(
          id,
          'body',
          false,
          this.options(),
        ),
      );
  }
  reindex(): void {
    const id = this.collection_id();
    if (id)
      void this.run(() =>
        this.api.reindexCollectionCollectionsCollectionIdReindexPost(
          id,
          'body',
          false,
          this.options(),
        ),
      );
  }
  reject(): void {
    const id = this.collection_id(),
      ontology = this.ontology();
    if (id && ontology)
      void this.run(() =>
        this.api.rejectOntologyCollectionsCollectionIdOntologiesOntologyIdRejectPost(
          id,
          ontology.id,
          'body',
          false,
          this.options(),
        ),
      );
  }

  async saveOntology(event: {
    schema: OntologySchema;
    approve: boolean;
  }): Promise<boolean> {
    const id = this.collection_id(),
      ontology = this.ontology();
    if (!id || !ontology) return false;
    const saved = await this.run(
      () =>
        this.api.editOntologyCollectionsCollectionIdOntologiesOntologyIdPatch(
          id,
          ontology.id,
          event.schema,
          'body',
          false,
          this.options(),
        ),
      false,
    );
    if (saved) this.editor()?.form.markAsPristine();
    if (saved && event.approve)
      await this.run(() =>
        this.api.approveOntologyCollectionsCollectionIdOntologiesOntologyIdApprovePost(
          id,
          ontology.id,
          'body',
          false,
          this.options(),
        ),
      );
    else if (saved) this.reload();
    return !!saved;
  }

  busy(status: string): boolean {
    return ['pending', 'processing'].includes(status);
  }
  status(value: string): string {
    return this.t.translate(`collections.states.${value}`);
  }
  async selectVersion(event: Event): Promise<void> {
    const target = event.target as HTMLSelectElement;
    const version = target.value;
    const previous = this.ontology()?.id ?? '';
    target.value = previous;
    if (version !== previous && (await this.confirmPendingChanges())) {
      this.selectedVersion.set(version);
      target.value = version;
    }
  }
  confirmPendingChanges(): Promise<boolean> {
    if (this.discardDecision) return this.discardDecision;
    const editor = this.editor();
    if (!editor?.editable() || !editor.form.dirty) return Promise.resolve(true);
    if (this.pending()) return Promise.resolve(false);
    this.discardDecision = this.resolvePendingChanges(editor).finally(() => {
      this.discardDecision = undefined;
    });
    return this.discardDecision;
  }
  private async resolvePendingChanges(
    editor: OntologyEditor,
  ): Promise<boolean> {
    const choice = await firstValueFrom(
      this.dialog.open(PendingChangesDialog).afterClosed(),
    );
    if (choice === 'discard') {
      editor.form.markAsPristine();
      return true;
    }
    if (choice !== 'save') return false;
    const schema = editor.draft();
    return schema ? this.saveOntology({ schema, approve: false }) : false;
  }
  private options() {
    return { context: createRequestLockContext(COLLECTION_ACTION) };
  }
  private reload(): void {
    this.list.reload();
    this.detail.reload();
    this.ontologies.reload();
  }
  private async run<T>(
    operation: () => Observable<T>,
    reload = true,
  ): Promise<T | undefined> {
    if (this.pending()) return undefined;
    this.actionError.set('');
    try {
      const value = await firstValueFrom(operation());
      if (reload) this.reload();
      this.snackbar.success(this.t.translate('collections.saved'));
      return value;
    } catch (error) {
      const message = getApiErrorMessage(error);
      this.actionError.set(message);
      this.snackbar.error(message);
      return undefined;
    }
  }
}

import {
  Component,
  computed,
  inject,
  linkedSignal,
  signal,
} from '@angular/core';
import { rxResource } from '@angular/core/rxjs-interop';
import { MatButtonModule } from '@angular/material/button';
import { MatDialogModule, MatDialogRef } from '@angular/material/dialog';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatIconModule } from '@angular/material/icon';
import { MatRadioModule } from '@angular/material/radio';
import { MatSelectModule } from '@angular/material/select';
import { Router } from '@angular/router';
import { TranslocoPipe } from '@jsverse/transloco';
import { createRequestLockContext, RequestLockService } from 'ngx-request-lock';
import { firstValueFrom } from 'rxjs';
import {
  AgentSettingsService,
  AgentSettingsUpdate,
  AgentType,
  RetrievalMode,
} from '../../../../api';
import { Auth } from '../../../../core/auth/auth';
import { AGENT_LABELS } from '../../../../core/models/agent';
import { Avatar } from '../avatar/avatar';

const SAVE_SETTINGS_LOCK_ID = 'agent-settings-save';

@Component({
  selector: 'app-administration-dialog',
  templateUrl: './administration-dialog.html',
  imports: [
    Avatar,
    MatButtonModule,
    MatDialogModule,
    MatFormFieldModule,
    MatIconModule,
    MatRadioModule,
    MatSelectModule,
    TranslocoPipe,
  ],
})
export class AdministrationDialog {
  private readonly api = inject(AgentSettingsService);
  private readonly dialog = inject(MatDialogRef<AdministrationDialog>);
  private readonly router = inject(Router);
  protected readonly auth = inject(Auth);

  protected readonly agentTypes = Object.values(AgentType);
  protected readonly agentLabels = AGENT_LABELS;
  protected readonly settings = rxResource({
    stream: () => this.api.getAgentSettingsAgentSettingsGet(),
  });
  private readonly activeAgent = computed(() =>
    this.settings.hasValue() ? this.settings.value().active_agent : undefined,
  );
  protected readonly selectedAgent = linkedSignal(this.activeAgent);
  protected readonly retrievalModes = [
    { value: RetrievalMode.Vector, label: 'Vector RAG' },
    { value: RetrievalMode.Graph, label: 'GraphRAG' },
    { value: RetrievalMode.Hybrid, label: 'Hybrid GraphRAG' },
  ];
  private readonly activeRetrievalMode = computed(() =>
    this.settings.hasValue() ? this.settings.value().retrieval_mode : undefined,
  );
  protected readonly selectedRetrievalMode = linkedSignal(
    this.activeRetrievalMode,
  );
  protected readonly saving = inject(RequestLockService).isPending(
    SAVE_SETTINGS_LOCK_ID,
  );
  protected readonly saveFailed = signal(false);
  protected readonly canSave = computed(() => {
    return (
      this.settings.hasValue() &&
      (this.selectedAgent() !== this.activeAgent() ||
        this.selectedRetrievalMode() !== this.activeRetrievalMode()) &&
      !this.saving() &&
      !this.auth.isLoggingOut()
    );
  });

  protected async save(): Promise<void> {
    const agent = this.selectedAgent();
    const mode = this.selectedRetrievalMode();
    if (!this.canSave()) return;

    this.saveFailed.set(false);
    try {
      const update: AgentSettingsUpdate = {
        active_agent: agent !== this.activeAgent() ? agent : undefined,
        retrieval_mode: mode !== this.activeRetrievalMode() ? mode : undefined,
      };
      await firstValueFrom(
        this.api.updateAgentSettingsAgentSettingsPut(update, 'body', false, {
          context: createRequestLockContext(SAVE_SETTINGS_LOCK_ID),
        }),
      );
      this.dialog.close();
    } catch {
      this.saveFailed.set(true);
    }
  }

  protected async logout(): Promise<void> {
    if (this.auth.isLoggingOut() || this.saving()) return;
    try {
      await this.auth.logout();
    } finally {
      this.dialog.close();
      await this.router.navigateByUrl('/login');
    }
  }
}

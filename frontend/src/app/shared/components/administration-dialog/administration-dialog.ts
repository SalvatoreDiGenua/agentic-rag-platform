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
import { MatIconModule } from '@angular/material/icon';
import { MatRadioModule } from '@angular/material/radio';
import { Router } from '@angular/router';
import { firstValueFrom } from 'rxjs';
import { AgentSettingsService, AgentType } from '../../../api';
import { Auth } from '../../../core/auth/auth';
import { AGENT_LABELS } from '../../../core/models/agent';
import { Avatar } from '../avatar/avatar';

@Component({
  selector: 'app-administration-dialog',
  templateUrl: './administration-dialog.html',
  imports: [
    Avatar,
    MatButtonModule,
    MatDialogModule,
    MatIconModule,
    MatRadioModule,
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
  protected readonly saving = signal(false);
  protected readonly saveFailed = signal(false);
  protected readonly canSave = computed(() => {
    const agent = this.selectedAgent();
    return (
      !!agent &&
      agent !== this.activeAgent() &&
      !this.saving() &&
      !this.auth.isLoggingOut()
    );
  });

  protected async save(): Promise<void> {
    const agent = this.selectedAgent();
    if (!agent || !this.canSave()) return;

    this.saving.set(true);
    this.saveFailed.set(false);
    try {
      await firstValueFrom(
        this.api.updateAgentSettingsAgentSettingsPut({ active_agent: agent }),
      );
      this.dialog.close();
    } catch {
      this.saveFailed.set(true);
    } finally {
      this.saving.set(false);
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

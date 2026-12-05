import { Component, computed, inject, input } from '@angular/core';
import { MatDialog, MatDialogModule } from '@angular/material/dialog';
import { MatTooltipModule } from '@angular/material/tooltip';

import { ChatSourceScope } from './chat-source-scope';
import { ChatCitation } from '../../../core/models/chat';
import { GetFileExtension } from '../../../shared/pipes/get-file-extension';
import { ChatCitationsDetail } from './chat-citations-detail';
import { TranslocoPipe, TranslocoService } from '@jsverse/transloco';

@Component({
  selector: 'app-chat-citations',
  templateUrl: './chat-citations.html',
  styleUrl: './chat-citations.scss',
  imports: [MatDialogModule, MatTooltipModule, GetFileExtension, TranslocoPipe],
})
export class ChatCitations {
  private readonly dialog = inject(MatDialog);
  private readonly transloco = inject(TranslocoService);

  readonly citations = input<ChatCitation[]>([]);
  readonly sourceScope = input<ChatSourceScope>({ kind: 'unknown' });

  readonly visibleCitations = computed(() => this.citations().slice(0, 2));

  readonly hasMoreCitations = computed(() => this.citations().length > 2);

  readonly additionalCitationsCount = computed(() =>
    Math.max(this.citations().length - 2, 0),
  );

  openDetails(): void {
    this.dialog.open(ChatCitationsDetail, {
      data: {
        citations: this.citations(),
        scope: this.sourceScope(),
      },
      ariaLabel: this.transloco.translate('citations.responseSources'),
      width: '95dvw',
      minWidth: '95dvw',
      height: '95dvh',
      panelClass: 'chat-citations-dialog',
    });
  }
}

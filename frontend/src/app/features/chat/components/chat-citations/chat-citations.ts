import { Component, computed, inject, input } from '@angular/core';
import { MatDialog, MatDialogModule } from '@angular/material/dialog';
import { MatTooltipModule } from '@angular/material/tooltip';

import { ChatCitation } from '../../../../core/models/chat';
import { GetFileExtension } from '../../../../shared/pipes/get-file-extension';
import { ChatCitationsDetail } from '../chat-citations-detail/chat-citations-detail';

@Component({
  selector: 'app-chat-citations',
  templateUrl: './chat-citations.html',
  styleUrl: './chat-citations.scss',
  imports: [MatDialogModule, MatTooltipModule, GetFileExtension],
})
export class ChatCitations {
  private readonly dialog = inject(MatDialog);

  readonly citations = input<ChatCitation[]>([]);
  readonly collectionId = input<string | undefined>();
  readonly collectionName = input<string | undefined>();
  readonly independentDocuments = input(false);

  readonly visibleCitations = computed(() => this.citations().slice(0, 2));

  readonly hasMoreCitations = computed(() => this.citations().length > 2);

  readonly additionalCitationsCount = computed(() =>
    Math.max(this.citations().length - 2, 0),
  );

  openDetails(): void {
    this.dialog.open(ChatCitationsDetail, {
      data: {
        citations: this.citations(),
        collectionId: this.collectionId(),
        collectionName: this.collectionName(),
        independentDocuments: this.independentDocuments(),
      },
      ariaLabel: 'Fonti e contesto della risposta',
      width: '95dvw',
      minWidth: '95dvw',
      height: '95dvh',
      panelClass: 'chat-citations-dialog',
    });
  }
}

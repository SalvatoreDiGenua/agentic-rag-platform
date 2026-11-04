import { TestBed } from '@angular/core/testing';
import { ActivatedRoute, Router } from '@angular/router';
import { Subject, of } from 'rxjs';
import { vi } from 'vitest';

import { ConversationsService } from '../../../api';
import { ChatHistoryStore } from '../../services/chat-history-store';
import { SnackbarService } from '../../services/snackbar';
import { ChatHistory } from './chat-history';

describe('ChatHistory: eliminazione delle conversazioni', () => {
  const deleteConversation = vi.fn();
  const refresh = vi.fn();
  const success = vi.fn();
  const warning = vi.fn();
  const error = vi.fn();
  const navigate = vi.fn();
  const parseUrl = vi.fn((url: string) => ({
    queryParams: {
      chat_id: new URL(url, 'http://localhost').searchParams.get('chat_id'),
    },
  }));
  const router = {
    url: '/shell/chat?chat_id=chat-1',
    navigate,
    parseUrl,
  };

  let component: ChatHistory;

  beforeEach(() => {
    vi.clearAllMocks();
    router.url = '/shell/chat?chat_id=chat-1';
    navigate.mockResolvedValue(true);

    TestBed.configureTestingModule({
      providers: [
        { provide: ActivatedRoute, useValue: {} },
        { provide: Router, useValue: router },
        {
          provide: ConversationsService,
          useValue: {
            deleteConversationConversationsConversationIdDelete:
              deleteConversation,
          },
        },
        { provide: ChatHistoryStore, useValue: { refresh } },
        { provide: SnackbarService, useValue: { success, warning, error } },
      ],
    });
    component = TestBed.runInInjectionContext(() => new ChatHistory());
  });

  afterEach(() => vi.restoreAllMocks());

  it('does not invoke the API when the user cancels', async () => {
    vi.spyOn(window, 'confirm').mockReturnValue(false);

    await component.deleteChat('chat-1', 'Conversazione di prova');

    expect(deleteConversation).not.toHaveBeenCalled();
    expect(refresh).not.toHaveBeenCalled();
    expect(component.deletingId()).toBeNull();
  });

  it('deletes the active chat, navigates to a fresh chat and refreshes history', async () => {
    vi.spyOn(window, 'confirm').mockReturnValue(true);
    deleteConversation.mockReturnValue(of(true));

    await component.deleteChat('chat-1', 'Conversazione di prova');

    expect(deleteConversation).toHaveBeenCalledExactlyOnceWith('chat-1');
    expect(navigate).toHaveBeenCalledWith(['/shell/chat'], {
      replaceUrl: true,
    });
    expect(refresh).toHaveBeenCalledOnce();
    expect(success).toHaveBeenCalledWith('Conversazione eliminata.');
    expect(component.deletingId()).toBeNull();
  });

  it('keeps the current chat open when another conversation is deleted', async () => {
    vi.spyOn(window, 'confirm').mockReturnValue(true);
    deleteConversation.mockReturnValue(of(true));

    await component.deleteChat('chat-2', 'Altra conversazione');

    expect(navigate).not.toHaveBeenCalled();
    expect(refresh).toHaveBeenCalledOnce();
  });

  it('blocks concurrent deletions and leaves the entry unchanged on failure', async () => {
    vi.spyOn(window, 'confirm').mockReturnValue(true);
    const pending = new Subject<boolean>();
    deleteConversation.mockReturnValue(pending.asObservable());

    const first = component.deleteChat('chat-1', 'Prima');
    expect(component.deletingId()).toBe('chat-1');
    await component.deleteChat('chat-2', 'Seconda');
    expect(deleteConversation).toHaveBeenCalledTimes(1);

    pending.error(new Error('network'));
    await first;

    expect(navigate).not.toHaveBeenCalled();
    expect(refresh).not.toHaveBeenCalled();
    expect(error).toHaveBeenCalledOnce();
    expect(component.deletingId()).toBeNull();
  });

  it('refreshes history when the backend reports that a chat is already missing', async () => {
    vi.spyOn(window, 'confirm').mockReturnValue(true);
    deleteConversation.mockReturnValue(of(false));

    await component.deleteChat('chat-1', 'Già cancellata');

    expect(refresh).toHaveBeenCalledOnce();
    expect(warning).toHaveBeenCalledWith('La conversazione non esiste più.');
    expect(navigate).toHaveBeenCalledOnce();
  });
});

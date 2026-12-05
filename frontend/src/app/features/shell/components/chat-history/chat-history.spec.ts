import { provideHttpClient, withInterceptors } from '@angular/common/http';
import {
  HttpTestingController,
  provideHttpClientTesting,
} from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { ActivatedRoute, Router } from '@angular/router';
import { requestLockInterceptor } from 'ngx-request-lock';
import { vi } from 'vitest';

import { provideApi } from '../../../../api';
import { ChatHistoryStore } from '../../../../shared/services/chat-history-store';
import { SnackbarService } from '../../../../shared/services/snackbar';
import { ChatHistory } from './chat-history';
import { TranslocoTestingModule } from '@jsverse/transloco';
import { italianTestTranslations } from '../../../../testing/transloco-test';

describe('ChatHistory: eliminazione delle conversazioni', () => {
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
  let http: HttpTestingController;

  beforeEach(() => {
    vi.clearAllMocks();
    router.url = '/shell/chat?chat_id=chat-1';
    navigate.mockResolvedValue(true);

    TestBed.configureTestingModule({
      imports: [
        TranslocoTestingModule.forRoot({
          langs: { it: italianTestTranslations },
          translocoConfig: { defaultLang: 'it', availableLangs: ['it'] },
          preloadLangs: true,
        }),
      ],
      providers: [
        { provide: ActivatedRoute, useValue: {} },
        { provide: Router, useValue: router },
        provideHttpClient(withInterceptors([requestLockInterceptor])),
        provideHttpClientTesting(),
        provideApi({ basePath: '/api' }),
        {
          provide: ChatHistoryStore,
          useValue: { refresh, collectionId: () => undefined },
        },
        { provide: SnackbarService, useValue: { success, warning, error } },
      ],
    });
    component = TestBed.runInInjectionContext(() => new ChatHistory());
    http = TestBed.inject(HttpTestingController);
  });

  afterEach(() => {
    http.verify();
    vi.restoreAllMocks();
  });

  it('does not invoke the API when the user cancels', async () => {
    vi.spyOn(window, 'confirm').mockReturnValue(false);

    await component.deleteChat('chat-1', 'Conversazione di prova');

    http.expectNone({ method: 'DELETE' });
    expect(refresh).not.toHaveBeenCalled();
    expect(component.deletingId()).toBeNull();
  });

  it('deletes the active chat, navigates to a fresh chat and refreshes history', async () => {
    vi.spyOn(window, 'confirm').mockReturnValue(true);
    const pending = component.deleteChat('chat-1', 'Conversazione di prova');
    http
      .expectOne({ method: 'DELETE', url: '/api/conversations/chat-1' })
      .flush(true);
    await pending;
    expect(navigate).toHaveBeenCalledWith(['/shell/chat'], {
      replaceUrl: true,
      queryParams: { collection_id: undefined },
    });
    expect(refresh).toHaveBeenCalledOnce();
    expect(success).toHaveBeenCalledWith('Conversazione eliminata.');
    expect(component.deletingId()).toBeNull();
  });

  it('keeps the current chat open when another conversation is deleted', async () => {
    vi.spyOn(window, 'confirm').mockReturnValue(true);
    const pending = component.deleteChat('chat-2', 'Altra conversazione');
    http
      .expectOne({ method: 'DELETE', url: '/api/conversations/chat-2' })
      .flush(true);
    await pending;

    expect(navigate).not.toHaveBeenCalled();
    expect(refresh).toHaveBeenCalledOnce();
  });

  it('blocks concurrent deletions and leaves the entry unchanged on failure', async () => {
    vi.spyOn(window, 'confirm').mockReturnValue(true);
    const first = component.deleteChat('chat-1', 'Prima');
    const request = http.expectOne({
      method: 'DELETE',
      url: '/api/conversations/chat-1',
    });
    expect(component.deletingId()).toBe('chat-1');
    expect(component.isDeleting()).toBe(true);
    await component.deleteChat('chat-2', 'Seconda');
    http.expectNone({ method: 'DELETE' });

    request.flush(null, { status: 500, statusText: 'Server Error' });
    await first;

    expect(navigate).not.toHaveBeenCalled();
    expect(refresh).not.toHaveBeenCalled();
    expect(error).toHaveBeenCalledOnce();
    expect(component.isDeleting()).toBe(false);
    expect(component.deletingId()).toBeNull();
  });

  it('refreshes history when the backend reports that a chat is already missing', async () => {
    vi.spyOn(window, 'confirm').mockReturnValue(true);
    const pending = component.deleteChat('chat-1', 'Già cancellata');
    http
      .expectOne({ method: 'DELETE', url: '/api/conversations/chat-1' })
      .flush(false);
    await pending;

    expect(refresh).toHaveBeenCalledOnce();
    expect(warning).toHaveBeenCalledWith('La conversazione non esiste più.');
    expect(navigate).toHaveBeenCalledOnce();
  });
});

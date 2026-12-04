import { provideHttpClient } from '@angular/common/http';
import {
  HttpTestingController,
  provideHttpClientTesting,
} from '@angular/common/http/testing';
import { ApplicationRef } from '@angular/core';
import { TestBed } from '@angular/core/testing';

import { provideApi } from '../../api';
import { ChatHistoryStore } from './chat-history-store';

const HISTORY_URL = '/api/conversations/history';
const summary = (id: string, title: string | null = null) => ({
  id,
  title,
  preview: 'Anteprima',
  collection_id: null,
  created_at: '2026-11-20T00:00:00Z',
});

describe('ChatHistoryStore', () => {
  let store: ChatHistoryStore;
  let http: HttpTestingController;

  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [
        provideApi({ basePath: '/api' }),
        provideHttpClient(),
        provideHttpClientTesting(),
      ],
    });
    store = TestBed.inject(ChatHistoryStore);
    http = TestBed.inject(HttpTestingController);
    TestBed.tick();
  });

  afterEach(() => http.verify());

  it('loads the summary and appends older conversations on request', async () => {
    http.expectOne(HISTORY_URL).flush({
      items: [summary('first', 'Titolo')],
      next_cursor: 'older-page',
    });
    await TestBed.inject(ApplicationRef).whenStable();
    expect(store.items().map(({ title }) => title)).toEqual(['Titolo']);

    store.loadMore();
    http.expectOne(`${HISTORY_URL}?cursor=older-page`).flush({
      items: [summary('second')],
      next_cursor: null,
    });
    expect(store.items().map(({ id, title }) => [id, title])).toEqual([
      ['first', 'Titolo'],
      ['second', 'Nuova conversazione'],
    ]);
    expect(store.hasMore()).toBe(false);
  });

  it('keeps the existing items after a page fails and cancels retry on refresh', async () => {
    http.expectOne(HISTORY_URL).flush({
      items: [summary('first')],
      next_cursor: 'older-page',
    });
    await TestBed.inject(ApplicationRef).whenStable();
    store.loadMore();
    http
      .expectOne(`${HISTORY_URL}?cursor=older-page`)
      .flush(null, { status: 500, statusText: 'Server Error' });
    expect(store.items().map(({ id }) => id)).toEqual(['first']);
    expect(store.loadMoreError()).toBe(true);

    store.loadMore();
    const retry = http.expectOne(`${HISTORY_URL}?cursor=older-page`);
    store.refresh();
    expect(retry.cancelled).toBe(true);
    TestBed.tick();
    http.expectOne(HISTORY_URL).flush({ items: [summary('refreshed')] });
    await TestBed.inject(ApplicationRef).whenStable();
    expect(store.items().map(({ id }) => id)).toEqual(['refreshed']);
    expect(store.loadMoreError()).toBe(false);
  });
});

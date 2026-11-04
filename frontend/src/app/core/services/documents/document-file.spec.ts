import { provideHttpClient } from '@angular/common/http';
import {
  HttpTestingController,
  provideHttpClientTesting,
} from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { firstValueFrom } from 'rxjs';
import { Configuration } from '../../../api';
import { DocumentFileService } from './document-file';

describe('DocumentFileService', () => {
  let service: DocumentFileService;
  let http: HttpTestingController;

  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [
        provideHttpClient(),
        provideHttpClientTesting(),
        { provide: Configuration, useValue: { basePath: '/api' } },
      ],
    });
    service = TestBed.inject(DocumentFileService);
    http = TestBed.inject(HttpTestingController);
  });

  afterEach(() => http.verify());

  it('requests PDF bytes, not JSON, with session credentials', async () => {
    const pending = firstValueFrom(service.getPdf('123-abc'));
    const req = http.expectOne('/api/documents/123-abc/file');

    expect(req.request.method).toBe('GET');
    expect(req.request.responseType).toBe('blob');
    expect(req.request.withCredentials).toBe(true);
    expect(req.request.headers.get('Accept')).toBe('application/pdf');

    const pdf = new Blob(['%PDF-1.4'], { type: 'application/pdf' });
    req.flush(pdf);
    expect(await pending).toBe(pdf);
  });

  it('encodes the document identifier before inserting it in the URL', async () => {
    const pending = firstValueFrom(service.getPdf('doc/123'));
    const req = http.expectOne('/api/documents/doc%2F123/file');
    req.flush(new Blob(['pdf'], { type: 'application/pdf' }));
    await pending;
  });
});

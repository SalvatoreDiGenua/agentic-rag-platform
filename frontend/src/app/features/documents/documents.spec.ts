import { HttpEventType, provideHttpClient } from '@angular/common/http';
import {
  HttpTestingController,
  provideHttpClientTesting,
} from '@angular/common/http/testing';
import { TestBed } from '@angular/core/testing';
import { provideApi } from '../../api';
import { SnackbarService } from '../../shared/services/snackbar';
import { Documents } from './documents';

describe('Documents bulk upload', () => {
  it('sends one multipart request and separates transfer from PDF processing', async () => {
    TestBed.configureTestingModule({
      providers: [
        provideHttpClient(),
        provideHttpClientTesting(),
        provideApi({ basePath: '/api', withCredentials: true }),
        {
          provide: SnackbarService,
          useValue: { success: vi.fn(), warning: vi.fn(), error: vi.fn() },
        },
      ],
    });
    const fixture = TestBed.createComponent(Documents);
    const component = fixture.componentInstance;
    const http = TestBed.inject(HttpTestingController);
    const pending = component.uploadFiles([
      new File(['first'], 'first.pdf'),
      new File(['second'], 'second.pdf'),
    ]);
    const request = http.expectOne({
      method: 'POST',
      url: '/api/documents/bulk',
    });
    expect(request.request.reportProgress).toBe(true);
    expect(request.request.withCredentials).toBe(true);
    expect(
      request.request.body.getAll('files').map((file: File) => file.name),
    ).toEqual(['first.pdf', 'second.pdf']);

    request.event({
      type: HttpEventType.UploadProgress,
      loaded: 25,
      total: 100,
    });
    expect(component.uploadProgress()).toBe(25);
    expect(component.uploadPhase()).toBe('uploading');
    request.event({
      type: HttpEventType.UploadProgress,
      loaded: 100,
      total: 100,
    });
    expect(component.uploadPhase()).toBe('processing');

    request.flush([
      { filename: 'first.pdf', document: { document_name: 'first.pdf' } },
      { filename: 'second.pdf', error: 'Invalid PDF file signature.' },
    ]);
    await pending;

    expect(component.isUploading()).toBe(false);
    expect(component.uploadFailures()).toEqual([
      { filename: 'second.pdf', error: 'Invalid PDF file signature.' },
    ]);
    http.verify();
  });
});

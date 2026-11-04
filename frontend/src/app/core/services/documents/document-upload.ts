import { HttpClient, HttpContext } from '@angular/common/http';
import { inject, Service } from '@angular/core';
import { Configuration } from '../../../api';

@Service()
export class DocumentUploadService {
  private readonly http = inject(HttpClient);
  private readonly api = inject(Configuration);

  upload(files: File[], context: HttpContext) {
    const body = new FormData();
    for (const file of files) body.append('files', file);

    return this.http.post(`${this.api.basePath}/documents/bulk`, body, {
      context,
      headers: { Accept: 'application/x-ndjson' },
      withCredentials: this.api.withCredentials,
      observe: 'events',
      responseType: 'text',
      reportUploadProgress: true,
      reportDownloadProgress: true,
    });
  }
}

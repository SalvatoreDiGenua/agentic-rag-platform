import { HttpClient, HttpContext } from '@angular/common/http';
import { inject, Service } from '@angular/core';
import { Configuration } from '../../../api';

@Service()
export class DocumentUploadService {
  private readonly http = inject(HttpClient);
  private readonly api = inject(Configuration);

  upload(files: File[], context: HttpContext, collectionId?: string) {
    const body = new FormData();
    for (const file of files) body.append('files', file);

    const path = collectionId
      ? `/collections/${encodeURIComponent(collectionId)}/documents`
      : '/documents/bulk';
    return this.http.post(`${this.api.basePath}${path}`, body, {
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

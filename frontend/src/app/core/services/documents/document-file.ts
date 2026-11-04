import { HttpClient, HttpContext } from '@angular/common/http';
import { inject, Service } from '@angular/core';
import { Observable } from 'rxjs';
import { Configuration } from '../../../api';

/**
 * Binary transport adapter for GET /documents/{documentId}/file.
 *
 * The OpenAPI-generated method currently advertises JSON and returns any.
 * Until the backend schema declares application/pdf and a binary body,
 * keep the blob responseType here instead of editing generated files.
 */
@Service()
export class DocumentFileService {
  private readonly http = inject(HttpClient);
  private readonly api = inject(Configuration);

  getPdf(documentId: string, context?: HttpContext): Observable<Blob> {
    return this.http.get(
      `${this.api.basePath}/documents/${encodeURIComponent(documentId)}/file`,
      {
        headers: { Accept: 'application/pdf' },
        context,
        responseType: 'blob',
        withCredentials: true,
      },
    );
  }
}

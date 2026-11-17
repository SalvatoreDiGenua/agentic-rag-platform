import { HttpContext } from '@angular/common/http';
import { inject, Service } from '@angular/core';
import { IngestionService } from '../../../api';

@Service()
export class DocumentUploadService {
  private readonly api = inject(IngestionService);
  private readonly keys = new WeakMap<File, Map<string, string>>();

  upload(files: File[], context: HttpContext, collectionId?: string) {
    const scope = collectionId ?? '@independent';
    const keys = files.map((file) => {
      let scopes = this.keys.get(file);
      if (!scopes) {
        scopes = new Map();
        this.keys.set(file, scopes);
      }
      let key = scopes.get(scope);
      if (!key) {
        key = crypto.randomUUID();
        scopes.set(scope, key);
      }
      return key;
    });
    return this.api.enqueueIngestionJobs(
      files,
      keys,
      collectionId,
      'events',
      true,
      { context },
    );
  }
}

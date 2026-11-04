import { HttpInterceptorFn } from '@angular/common/http';
import { inject } from '@angular/core';
import { Configuration } from '../../../../api';

// Authenticate via an HttpOnly cookie, never a JavaScript bearer token.
export const authInterceptor: HttpInterceptorFn = (req, next) => {
  const base = inject(Configuration).basePath ?? '';
  const matches = base.length > 0 && req.url.startsWith(base + '/');
  return next(matches ? req.clone({ withCredentials: true }) : req);
};

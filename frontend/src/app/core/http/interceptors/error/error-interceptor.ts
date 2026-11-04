import { HttpErrorResponse, HttpInterceptorFn } from '@angular/common/http';
import { inject } from '@angular/core';
import { Router } from '@angular/router';
import { Auth } from '../../../auth/auth';
import { catchError, throwError } from 'rxjs';
import { ApiHttpError } from '../../../services/api-error/api-http-error';
import {
  getApiErrorMessage,
  getTechnicalErrorMessage,
} from '../../../services/api-error/api-error-message';
import { SnackbarService } from '../../../../shared/services/snackbar';

export const errorInterceptor: HttpInterceptorFn = (req, next) => {
  const snackbar = inject(SnackbarService);
  const router = inject(Router);
  const auth = inject(Auth);

  return next(req).pipe(
    catchError((error: unknown) => {
      if (!(error instanceof HttpErrorResponse)) {
        return throwError(() => error);
      }

      const apiError = new ApiHttpError(
        error.status,
        getTechnicalErrorMessage(error),
        error.url ?? req.url,
      );

      if (error.status === 401 && !req.url.endsWith('/auth/login')) {
        auth.expire();
        if (!req.url.endsWith('/auth/me')) {
          const returnUrl = router.url.startsWith('/shell')
            ? router.url
            : '/shell/chat';
          void router.navigate(['/login'], { queryParams: { returnUrl } });
        }
      }
      if (!req.url.endsWith('/auth/me'))
        snackbar.error(getApiErrorMessage(apiError));

      return throwError(() => apiError);
    }),
  );
};

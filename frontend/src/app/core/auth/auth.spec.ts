import {
  HttpTestingController,
  provideHttpClientTesting,
} from '@angular/common/http/testing';
import { provideHttpClient, withInterceptors } from '@angular/common/http';
import { TestBed } from '@angular/core/testing';
import { requestLockInterceptor } from 'ngx-request-lock';
import { Configuration } from '../../api';
import { Auth } from './auth';

describe('Auth', () => {
  let auth: Auth;
  let http: HttpTestingController;
  beforeEach(() => {
    TestBed.configureTestingModule({
      providers: [
        provideHttpClient(withInterceptors([requestLockInterceptor])),
        provideHttpClientTesting(),
        {
          provide: Configuration,
          useValue: new Configuration({
            basePath: 'http://localhost:8000',
            withCredentials: true,
          }),
        },
      ],
    });
    auth = TestBed.inject(Auth);
    http = TestBed.inject(HttpTestingController);
  });
  afterEach(() => http.verify());

  it('restores the login session using a server cookie', async () => {
    const restored = auth.restore();
    const request = http.expectOne('http://localhost:8000/auth/me');
    expect(request.request.withCredentials).toBe(true);
    request.flush({ id: 'operator' });
    expect(await restored).toBe(true);
    expect(auth.user()?.id).toBe('operator');
  });

  it('does not authenticate a missing or expired cookie', async () => {
    const restored = auth.restore();
    http
      .expectOne('http://localhost:8000/auth/me')
      .flush({}, { status: 401, statusText: 'Unauthorized' });
    expect(await restored).toBe(false);
    expect(auth.isAuthenticated()).toBe(false);
  });

  it('sends credentials and clears user state on logout', async () => {
    const login = auth.login('operator', 'secret');
    expect(auth.isLoggingIn()).toBe(true);
    const req = http.expectOne('http://localhost:8000/auth/login');
    expect(req.request.body).toEqual({
      username: 'operator',
      password: 'secret',
    });
    expect(req.request.withCredentials).toBe(true);
    req.flush({ id: 'operator' });
    await login;
    expect(auth.isLoggingIn()).toBe(false);
    expect(auth.isAuthenticated()).toBe(true);
    const logout = auth.logout();
    expect(auth.isLoggingOut()).toBe(true);
    http
      .expectOne('http://localhost:8000/auth/logout')
      .flush(null, { status: 204, statusText: 'No Content' });
    await logout;
    expect(auth.isLoggingOut()).toBe(false);
    expect(auth.isAuthenticated()).toBe(false);
  });
});

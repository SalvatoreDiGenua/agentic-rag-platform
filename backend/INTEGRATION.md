# FE/BE integration contract (feat/fe-integration)

## Operator login
The backend uses **one configured operator account**, not the legacy anonymous `user_id` mock. Set `AUTH_USERNAME`, `AUTH_PASSWORD_HASH` (generated with `python -m app.security.sessions`), `AUTH_SESSION_SECRET` (32+ random characters), and `AUTH_COOKIE_SECURE=true` behind HTTPS. Never commit real credentials. Restart the backend after changing them.

- `POST /auth/login` JSON `{"username":"operator","password":"..."}` -> `{"id":"operator"}` + HttpOnly SameSite=Lax session cookie (8 hours).
- `GET /auth/me` verifies that cookie after reload.
- `POST /auth/logout` clears it.
- Protected: `/chat`, `/conversations`, `/documents`, `/retrieval`. `/health` remains public.
- Cookie authentication is enforced on the backend, not solely by Angular route guards.
- Configure allowed CORS origins using `CORS_ORIGINS`; on unsafe browser requests, the origin is validated.
- Operator-only prototype: **no multi-user account lifecycle, tenant isolation, brute-force throttling or server-side session revocation** yet. Add those before making this a public multi-user service.

## Existing OpenAPI endpoints
The generated Angular API directory is **regenerated only**, never hand-edited:
`cd frontend && npm run generate:api` while the backend is running. The Angular login/session service now calls the generated `AuthService` (`loginAuthLoginPost`, `meAuthMeGet`, `logoutAuthLogoutPost`) and the document table calls the generated `DocumentsService.listDocumentsDocumentsGet`. Document and login data shapes are imported from the generated models.

`GET /documents` lists `DocumentSummary` records. `POST /documents` accepts one PDF per request. `GET /documents/{id}/file` returns PDF bytes. The generated `getFileDocumentsDocumentIdFileGet` currently documents `application/json` / `any`, so it cannot safely decode PDF bytes. `DocumentFileService` intentionally requests `responseType: 'blob'` and `Accept: application/pdf` until the FastAPI OpenAPI response advertises a binary PDF and the client is regenerated.

`POST /conversations`, `GET /conversations`, `GET /conversations/{id}` and `DELETE /conversations/{id}` are generated-client operations. `POST /conversations/{id}/messages` accepts multipart form for traditional JSON responses.

`POST /conversations/{id}/messages/stream` accepts `{"query":"..."}` and sends NDJSON `content`, `citations` and `done` events. **The agent executes first and grounding checks complete before text is emitted.** This is a streaming HTTP delivery contract, not token-by-token LLM streaming; the initial model latency remains. This avoids leaking unverified draft claims. File uploads are not yet supported on the streaming route. `ChatStreamService` deliberately keeps `fetch` with a readable stream: OpenAPI Generator's `streamMessageConversationsConversationIdMessagesStreamPost` currently expects a JSON response and Angular `HttpClient` buffers the entire result. Its request body is nevertheless typed using the generated `StreamMessageRequest`.

## Development / deployment
Angular's `baseApiUrl` is `http://localhost:8000` during local development and `/api` in the Docker build. Nginx strips the `/api/` prefix when proxying to FastAPI. Run both apps on a common hostname (or use approved localhost origins) for HttpOnly cookies. When using HTTPS, configure `AUTH_COOKIE_SECURE=true`.

# Smart Collections frontend verification

Implemented the collection workspace in the existing Angular 22 Material/Tailwind design. No UI dependencies were added. The brief and committed `frontend/DESIGN.md` supplied product and visual direction; the frontend subagent used those instead of conducting a separate design interview.

## Delivered behavior

- Lazy collection list and detail routes: `/shell/collections` and `/shell/collections/:collection_id`. Independent documents remain available at `/shell/documents`.
- Collection creation accepts an optional name. Metadata updates send only changed fields, preserving automatic ownership of untouched fields. Rename, description, keywords, regeneration and confirmed cascading deletion are available.
- The existing document uploader and per-document graph states accept collection scope, retaining NDJSON upload progress, partial file results, retry, deletion and request locks. Upload completion refreshes the collection document count.
- The ontology tab shows generation/reindex status, recoverable errors, generic/approved mode, version selection and evidence. Structured draft forms support classes, labels, descriptions, parent classes, properties, domain/range and synonyms. Saving precedes approval; approved, superseded and rejected versions are read-only. Evidence remains attached to its original row after another row is removed. Active jobs refresh every five seconds without discarding dirty draft edits.
- New chats choose a collection or independent documents. Conversation creation captures that scope; existing conversations recover scope from the persisted response, ignoring a conflicting query parameter. Separate draft queues prevent messages from different newly selected collections sharing a conversation. History requests use the current scope.
- Italian/English translations cover new collection workflows and the document page. The toolbar language picker initializes the existing Language service and persists the selected language. Existing unrelated chat/shell text retains its prior translations and hardcoded Italian copy.
- The TypeScript API client was regenerated using OpenAPI Generator 7.25.0 from `backend/openapi.smart-collections.json`, then formatted with the repository's Prettier configuration. Generated contracts were not edited by hand.

## Automated checks

Final checks ran using Angular CLI MCP against `frontend` on 2026-11-11:

| Check | Result |
| --- | --- |
| Production build | Passed |
| ESLint | Passed |
| Vitest | 65 passed across 17 files |
| Impeccable detector | No findings on collection, chat and document targets |

The production build reports budget warnings: initial bundle 743.44 kB against a 500 kB warning threshold; citation detail styles 6.17 kB and chat markdown styles 4.88 kB against 4 kB warning thresholds. Error thresholds were not exceeded. Collection code is lazy loaded, approximately 72.94 kB raw / 15.65 kB estimated transfer.

New tests cover collection listing/independent navigation, optional-name creation, duplicate request locks, partial metadata updates, error recovery, queued ontology states, save-before-approve sequencing, deletion confirmation and avoiding detail reload after deletion. Editor tests cover invalid identifiers, nonempty class validation, evidence retention and read-only/pending behavior. Chat tests cover asynchronous collection option selection, persisted scope overriding query scope and separate simultaneous draft queues. The document test verifies collection-specific NDJSON upload without requesting independent documents. Existing streaming, document, citation, authentication and administration tests pass.

## Browser checks

Chrome DevTools MCP inspected the real Angular devserver on port 5200 against the coordinator's isolated PostgreSQL test backend on port 8000. Model/extraction/embedding fixtures supplied deterministic collection outputs; no external evaluation results were inferred.

The browser created `Browser test collection`, renamed it, updated its description, requested metadata regeneration, reviewed its uploaded PDF, generated an ontology, edited a class label/description, saved and approved version 1, observed graph queued/ready states, generated and rejected version 2, and verified version 1 remained active. The browser created a scoped conversation and displayed only the test PDF in its document listing. Reloading that conversation with another collection ID in the URL retained its persisted scope. The independent document page remained empty. The collection was deleted through its explicit confirmation; its test document and conversation were removed, and preexisting collections were preserved.

Desktop and 390x844 mobile/reduced-motion renders were inspected. Mobile page and body scroll widths were both 390 pixels. The document table scrolls within its own container.

Final mobile Lighthouse snapshot audits:

| Surface | Accessibility | Best practices | SEO | Agentic browsing | Failed audits |
| --- | --- | --- | --- | --- | --- |
| Collection documents | 100 | 100 | 100 | 100 | 0 |
| Collection ontology | 100 | 100 | 100 | 100 | 0 |

The audit caught a language-button label/name mismatch, which was fixed by displaying the full language name before rerunning. Temporary Lighthouse reports were returned at:

- Documents JSON: `C:\Users\SALVAT~1\AppData\Local\Temp\chrome-devtools-mcp-bWlAq3\report.json`
- Documents HTML: `C:\Users\SALVAT~1\AppData\Local\Temp\chrome-devtools-mcp-wpmFU2\report.html`
- Ontology JSON: `C:\Users\SALVAT~1\AppData\Local\Temp\chrome-devtools-mcp-9MnolQ\report.json`
- Ontology HTML: `C:\Users\SALVAT~1\AppData\Local\Temp\chrome-devtools-mcp-90RRZT\report.html`

## Verification limits

Chrome's file-upload and screenshot-save tools rejected both configured workspace paths as outside the tool's roots. Screenshots were inspected inline but could not be saved through that tool. The coordinator uploaded the synthetic PDF through the actual API, while the Angular test verified the scoped browser upload transport and progress contract. The temporary repository copy of that PDF was removed. `frontend/.angular/cache` was already ignored and no extra cache exclusions were added.

Browser snapshots used the development server; production compilation passed separately. Lighthouse snapshot checks cover the inspected states, not an exhaustive accessibility certification. No real-provider ontology quality or RAG benchmark improvement was measured by the frontend work.

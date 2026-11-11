# Automatic collection routing: frontend

The full-width native select and separate scope strip are replaced by a compact Angular Material menu beside the chat title. The existing Material/Tailwind palette, typography, history, composer, stream, tools and citations remain in place.

## Scope and recovery

- `/shell/chat` starts in automatic mode. An explicit `collection_id` starts manually in that collection; `scope=independent` explicitly starts with independent documents.
- The first queued question calls `POST /conversations/start`. Streaming begins only after the response supplies a selected, persisted conversation.
- Ambiguous, no-match and unavailable results retain the first question and queue without sending a RAG request. Inline candidate choices or the header's manual menu resume the same queue. A second click cannot create a second startup while one is processing.
- Automatic and manual-independent drafts use different worker keys. Collection drafts also remain separate. Startup completion only navigates when the current URL still identifies its original draft.
- Cancelling an unpersisted draft detaches its worker. A late startup response cannot stream, navigate or overwrite a newer draft. A fresh question uses its requested scope, including after failed manual recovery.
- Existing conversation IDs read their scope and optional routing mode from the persisted conversation; URL scope parameters cannot override them. Their menu offers scope information and a new-chat action instead of switching scope.
- New routing/header copy is translated in Italian and English.

## Verification

The API client was regenerated from `backend/openapi.smart-collections.json` with the repository's OpenAPI generator, then formatted with the existing Prettier setup. No generated files were edited manually and no dependencies were added.

Angular CLI MCP verification:

- 74 tests passed across 18 files, including first-question recovery for all three unresolved states, exactly-once resumption, separate initial scopes, startup cancellation races, failed-manual recovery cancellation, compact Material menu choices and persisted scope behavior.
- Production build passed. Existing budget warnings remain for the initial bundle (744.51 kB against a 500 kB warning budget), citation detail CSS and markdown CSS.
- Lint passed; frontend diff whitespace check passed.
- Impeccable detection of the changed templates exited successfully with no reported findings. Taste source lint in app mode reported zero failures and warnings.
- Hallmark's standalone-template source scan cannot resolve the project's global focus/overflow rules or Material interaction styles. Its missing-focus/overflow/state reports are false positives for these templates: `src/styles.scss` supplies `html, body { overflow-x: clip }`, `:focus-visible`, and reduced-motion handling; installed Material buttons/menu supply interaction states. Angular interpolation also produces long-label warnings. The established brand/system is preserved.

ChromeDevTools browser verification passed against a private deterministic API fixture at port 8001, with the unchanged frontend development server at port 5200. Verified automatic AI Act routing, ambiguous-question recovery with exactly one stream, no-match cancellation, timeout recovery from the header menu, independent mode without classification, persisted scope after reload, keyboard selection and a 390px mobile viewport without horizontal overflow. The fixture exercises real routing and persistence while replacing classification/stream output. It does not validate provider quality or live production documents. A separate live gateway smoke check and backend evidence are recorded in `AUTO_COLLECTION_ROUTING_PLAN.md`.

# Mori & Silas

Mori & Silas is a private React and FastAPI prototype. The backend includes a
versioned SQLite data foundation plus server-backed session, message, turn,
message-action, search, and synchronized-setting APIs. The front end now treats
those server resources as the official main-timeline authority through one
Repository. The turn path uses a fixed, controllable Provider substitute and
persists Mori and Silas messages; it does not connect to a real model. The
legacy `/api/chat` endpoint still returns a fixed reply and does not save its
request, but the formal chat controller no longer calls it.

## Requirements

- Node.js `^20.19.0` or `>=22.12.0`; this setup was verified with Node.js
  `24.14.0`
- pnpm `11.9.0`
- Python `3.12`; this setup was verified with Python `3.12.13`

The exact front-end package versions are declared in `package.json` and locked in
`pnpm-lock.yaml`. The directly used Python package versions are pinned in
`backend/requirements.txt`.

## Local configuration

The real local application configuration must not be committed.

PowerShell:

```powershell
Copy-Item src/config/appConfig.example.js src/config/appConfig.js
Copy-Item backend/.env.example backend/.env
```

macOS or Linux:

```bash
cp src/config/appConfig.example.js src/config/appConfig.js
cp backend/.env.example backend/.env
```

After copying `appConfig.example.js`, replace
`REPLACE_WITH_A_LOCAL_SHA256_HEX_DIGEST` with a locally generated SHA-256 hex
digest for the ritual door password. Do not put the password itself in the file.
This browser-side password check creates an entry ritual only; it is not secure
authentication.

The copied local file is optional for dependency installation and production
builds. When it is absent, Vite uses the committed example configuration so a
clean checkout remains buildable; the placeholder digest does not unlock the
ritual door. A real local configuration is still ignored and must never be
committed.

`DATABASE_PATH` selects the SQLite file used by the explicit migration command.
Relative paths are resolved from `backend/`. The model variables remain reserved
for a later stage. Keep all placeholder or real secret values on the server only.
Never expose them through Vite variables or front-end source files.

`WHOLE_MIND_RUNTIME_TYPED_INGRESS_CHAT_MODE` is a developer-controlled,
server-only gate for the typed Chat ingress substrate. It defaults to `off` and
is read into an immutable snapshot when `create_app()` runs; changing it requires
a server restart. `shadow` performs only bounded, discardable pre-admission
observation and does not change Home chat. `active` fails closed before Home turn
persistence because F1-2 has no accepted authoritative Active capability.
Malformed values use an observable effective-Off snapshot and do not prevent
ordinary Home startup.

## Front-end setup

Install dependencies:

```powershell
pnpm install --frozen-lockfile
```

Start Vite on the project's development port:

```powershell
pnpm run dev --port 5188
```

Open:

```text
http://localhost:5188/
```

The `dev` script already binds Vite to the local machine. Without the explicit
port argument, Vite starts from its default port and may choose the next available
one.

Build the front end:

```powershell
pnpm run build
```

Run the front-end Repository, settings-state, local-overlay, and interrupted-generation tests:

```powershell
pnpm run test:frontend
```

The front-end tests use Node.js's built-in test runner and controlled transport
or browser-storage substitutes. They do not require a browser, a running
server, private data, or additional test dependencies.

## Back-end setup

Create a virtual environment from the project root:

```powershell
python -m venv backend/.venv
```

Install the pinned dependencies:

```powershell
backend/.venv/Scripts/python.exe -m pip install -r backend/requirements.txt
```

Initialize the database before starting FastAPI:

```powershell
Set-Location backend
./.venv/Scripts/python.exe -m app.db.migrator upgrade
./.venv/Scripts/python.exe -m uvicorn app.main:app --port 8000 --no-access-log
```

Startup validates that the database file exists, all repository migrations are
applied with matching checksums, and the default Home session exists. It fails
closed when any check fails; it never creates or upgrades a database implicitly.
On a valid current schema, startup conditionally changes only expired `pending`
turn attempts to `failed / TURN_ATTEMPT_INTERRUPTED`; it does not retry them or
call the Provider automatically.

The backend listens locally on port `8000`. During development,
`vite.config.js` forwards browser requests beginning with `/api` from the Vite
server to that backend port. The front end therefore calls `/api/chat` as a
same-origin relative URL.

Search terms are private content carried in the request query string. Until a
redacted structured access log exists, every supported Uvicorn startup command
must keep access logging disabled with `--no-access-log`. Future reverse proxies
and deployment layers must likewise avoid recording query strings that contain
search terms. Production logging and deployment configuration are outside this
stage.

## SQLite setup

Run migrations explicitly from `backend/`:

```powershell
Set-Location backend
./.venv/Scripts/python.exe -m app.db.migrator upgrade
```

The command uses `DATABASE_PATH` when set and otherwise creates
`backend/data/mori-silas.sqlite3`. It applies immutable numbered SQL migrations,
requires applied history to remain consecutive from `0001`, checks SHA-256
values for already applied files, and creates the single default home session
with the same deterministic UUID in every fresh database.

`0003_message_authority.sql` adds `turns`, `messages.turn_id`, and the strictly
positive `messages.version`. Upgrading from `0002` preserves existing message
IDs, references, favorite/recall/delete state, and gives every existing message
`turn_id = NULL` and `version = 1`. A failed `0003` transaction rolls back the
table, columns, indexes, and migration record together. There is no automatic
downgrade; take and validate a backup before applying migrations to real data.

The backup helper requires an existing readable source database and rejects a
source that resolves to the destination. It writes to a same-directory temporary
file, verifies `PRAGMA integrity_check`, and atomically replaces the requested
backup only after validation, so a failed attempt does not overwrite a known-good
backup.

Application startup does not silently create or alter the schema. Each
server-backed API request opens and closes its own SQLite connection; connections
are never shared concurrently across requests. Request connections disable
SQLite's thread-affinity check because FastAPI may enter and exit a synchronous
dependency on different worker threads; ownership and transaction boundaries
remain request-local.

## Back-end tests

Run the API contract tests from the project root:

```powershell
Set-Location backend
./.venv/Scripts/python.exe -m unittest discover -s tests -v
```

The tests use Python's standard library and temporary SQLite files. They cover
the API contract, strict application startup, fresh and repeated migrations,
applied-history gaps, checksum rejection, transaction rollback, concurrent
migration locking, safe atomic backup and restore, message idempotency,
payload-conflict rejection, references, soft deletion, stable cursor
pagination, setting defaults and validation, optimistic version conflicts,
corrupt-setting failure behavior, repeated concurrent setting writes, the
`0002 -> 0003` migration and rollback, turn creation/replay/retry/cancel,
attempt isolation, startup recovery, Provider failure, full-batch regeneration,
message actions, search privacy, and concurrency races. They do not use real
configuration, a real chat database, an external model, or a running server.

Before accepting a message-authority change, run the complete local matrix rather
than only the new tests:

```powershell
Set-Location backend
./.venv/Scripts/python.exe -m unittest discover -s tests -v
./.venv/Scripts/python.exe -m compileall app tests
Set-Location ..
pnpm run test:frontend
pnpm run build
git diff --check
```

The migration tests create only temporary databases. Do not point tests at a
private chat database, and do not print request bodies, search terms, Provider
output, SQL, paths, settings, or secrets while diagnosing failures.

## Files that must not be committed

Never commit:

- `src/config/appConfig.js`
- `backend/.env`
- Any `.env` or `.env.*` file other than an intentional `.env.example`
- API keys, passwords, tokens, private keys, certificates, or credential exports
- `node_modules`, `dist`, Python virtual environments, caches, logs, or local
  database files
- SQLite WAL/SHM files, backup files, or server attachment directories

The repository `.gitignore` excludes the current local configuration and common
generated or secret files while allowing safe example templates.

## Current API

The browser initializes the default session and consumes messages, turns,
message actions, search, pagination, and synchronized settings through one
unified Repository. Server resources are the main timeline's sole authority.
The browser stores only the draft, custom-background overlay, a minimal active
turn recovery record, and untouched legacy records exposed through a separate
read-only “旧本机记录（待导入）” page. It never falls back to those old records
when the server is unavailable.

```text
GET /api/health
POST /api/chat
GET /api/sessions
GET /api/sessions/{session_id}/messages
POST /api/sessions/{session_id}/messages
GET /api/sessions/{session_id}/messages/search
DELETE /api/sessions/{session_id}/messages/{message_id}
PATCH /api/sessions/{session_id}/messages/{message_id}/favorite
POST /api/sessions/{session_id}/messages/{message_id}/recall
POST /api/sessions/{session_id}/turns
GET /api/sessions/{session_id}/turns/{client_turn_id}
POST /api/sessions/{session_id}/turns/{client_turn_id}/retry
POST /api/sessions/{session_id}/turns/{client_turn_id}/cancel
GET /api/sessions/{session_id}/settings
PATCH /api/sessions/{session_id}/settings/{key}
```

`POST /api/chat` currently accepts a JSON object with a string `message` field
and returns a fixed reply. All endpoints use the same response envelope:

```json
{
  "ok": true,
  "data": {},
  "error": null
}
```

Errors use the inverse form: `ok` is `false`, `data` is `null`, and `error`
contains stable `code` and `message` strings.

The application rejects HTTP request bodies larger than 192 KiB with
`413 PAYLOAD_TOO_LARGE` before route validation. Message content, metadata size,
metadata nesting, identifiers, and the total semantic payload also have stricter
field-level limits.

`POST /api/sessions/{session_id}/messages` accepts only Mori-authored
`text`, `link`, and `nudge` messages. The first successful write returns HTTP
`201`; an identical retry with the same `client_id` returns the original message
with HTTP `200` and `replayed: true`. Reusing that ID for different semantic
content returns `409 MESSAGE_IDEMPOTENCY_CONFLICT`.

Message listing returns the latest page in display order and uses an opaque,
versioned Base64URL cursor to fetch older pages. Deletion is soft, scoped to the
session, and idempotent. Every message response includes `version` and nullable
`turn_id`; recalled and deleted content is filtered from ordinary responses.
Search is session-scoped and reads only current, visible `text`, `link`, and
`nudge` content—not recall originals, deleted content, metadata, or Provider
output.

`POST /turns` accepts a client UUID `client_turn_id`. A `submit` turn atomically
saves one bounded Mori `text`/`link` batch and `pending` attempt before calling
the fixed Provider outside any database transaction. A second short transaction
saves the complete Silas batch and terminal state. Responses use `201` for a
first handled creation, `202` for a reliably saved pending resource that needs
recovery, and `200` for replays and turn operations. Provider or response
contract failures keep Mori messages and return an identified failed turn;
only a datastore failure before reliable turn creation returns a resource-less
`503`.

Turn GET, retry, and cancel are addressed by `client_turn_id`. Each new attempt
increments `attempt_no`; completion, failure, cancellation, and expiry recovery
are conditional on the current pending attempt, so late results are discarded.
`nudge` remains an independent Mori message with `turn_id = NULL`: creating one
does not create a turn, call this Provider, or fabricate a Silas reply.

Favorite and recall actions use `expected_version`; effective changes increment
the version, same-value replays are idempotent, and stale different changes
return stable conflicts. Regeneration uses `POST /turns` with `kind =
"regenerate"`, validates the latest complete visible Silas batch before and
after the Provider call, preserves the old batch on every failure, and soft
deletes only that full batch after the replacement is saved atomically. The
fixed-reply `/api/chat` compatibility endpoint still does not store messages or
call a real model.

The setting API exposes only `remark`, `backgroundId`, `nudgeSuffix`, `muted`,
`aiStatus`, `userStatus`, and `userCustomStatus`, in that fixed order. Missing
rows are returned as effective defaults with version `0` and are not inserted by
GET. PATCH validates and normalizes one key at a time, requires an
`expected_version`, and writes under `BEGIN IMMEDIATE`. An effective no-op is a
safe replay even with a stale expected version; a different stale value returns
`409 SETTING_VERSION_CONFLICT`. Corrupt stored values and SQLite failures fail
closed as private `503 DATASTORE_UNAVAILABLE` responses.

Front-end initialization strictly calls `GET /api/sessions` before the settings
GET and never writes defaults back. Each synchronized key keeps its own confirmed
value and version; PATCH uses that version, adopts only a valid server response,
and refreshes per key after `409 SETTING_VERSION_CONFLICT`. Network and 503
failures keep the previous confirmed value and expose retry without creating a
second local settings authority.

The browser continues to store messages, drafts, generation recovery, and a
dedicated custom-background overlay. Compatibility reads from the legacy
settings object are limited to the old custom image and enabled marker; the
other seven legacy fields are neither displayed as synchronized values nor
uploaded. Local images never send `customBackground` or
`backgroundId = "custom"` to the server.

`customBackground`, `backgroundAttachmentId`, `backgroundId = "custom"`,
drafts, generation recovery, ritual state, recent welcomes, attachments, and
old `localStorage` import are intentionally outside stage 2B-2.

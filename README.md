# Mori & Silas

Mori & Silas is a private React and FastAPI prototype. The backend includes a
versioned SQLite data foundation plus server-backed session, message, and
synchronized-setting APIs. The current chat endpoint still returns a fixed
reply; it does not connect to a real model or save `/api/chat` requests.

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
./.venv/Scripts/python.exe -m uvicorn app.main:app --port 8000
```

Startup validates that the database file exists, all repository migrations are
applied with matching checksums, and the default Home session exists. It fails
closed when any check fails; it never creates or upgrades a database implicitly.

The backend listens locally on port `8000`. During development,
`vite.config.js` forwards browser requests beginning with `/api` from the Vite
server to that backend port. The front end therefore calls `/api/chat` as a
same-origin relative URL.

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
corrupt-setting failure behavior, and repeated concurrent setting writes. They
do not use real configuration, a real chat database, an external model, or a
running server.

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

The browser now initializes the default session and consumes the stage 2B-2
synchronized-setting API through one unified Repository. Message methods remain
browser-backed until stage 2B-3B; the controller does not mix two repositories.

```text
GET /api/health
POST /api/chat
GET /api/sessions
GET /api/sessions/{session_id}/messages
POST /api/sessions/{session_id}/messages
DELETE /api/sessions/{session_id}/messages/{message_id}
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
session, and idempotent. The fixed-reply `/api/chat` endpoint still does not
store messages or call a model.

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

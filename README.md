# Mori & Silas

Mori & Silas is a private React and FastAPI prototype. The current backend exposes
a health endpoint and a fixed chat reply; it does not connect to a real model or
database yet.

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

The backend environment template currently reserves names for future database and
model integrations. The fixed-reply backend does not consume these variables yet.
Keep all placeholder or real secret values on the server only. Never expose them
through Vite variables or front-end source files.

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

Run the interrupted-generation recovery tests:

```powershell
pnpm run test:frontend
```

The recovery tests use Node.js's built-in test runner. They do not require a
browser, a running server, or additional test dependencies.

## Back-end setup

Create a virtual environment from the project root:

```powershell
python -m venv backend/.venv
```

Install the pinned dependencies:

```powershell
backend/.venv/Scripts/python.exe -m pip install -r backend/requirements.txt
```

Start FastAPI:

```powershell
Set-Location backend
./.venv/Scripts/python.exe -m uvicorn app.main:app --port 8000
```

The backend listens locally on port `8000`. During development,
`vite.config.js` forwards browser requests beginning with `/api` from the Vite
server to that backend port. The front end therefore calls `/api/chat` as a
same-origin relative URL.

## Back-end tests

Run the API contract tests from the project root:

```powershell
Set-Location backend
./.venv/Scripts/python.exe -m unittest discover -s tests -v
```

The tests use Python's standard library and the ASGI application directly. They
do not require real configuration, an external model, a database, or a running
server.

## Files that must not be committed

Never commit:

- `src/config/appConfig.js`
- `backend/.env`
- Any `.env` or `.env.*` file other than an intentional `.env.example`
- API keys, passwords, tokens, private keys, certificates, or credential exports
- `node_modules`, `dist`, Python virtual environments, caches, logs, or local
  database files

The repository `.gitignore` excludes the current local configuration and common
generated or secret files while allowing safe example templates.

## Current API

```text
GET /api/health
POST /api/chat
```

`POST /api/chat` currently accepts a JSON object with a string `message` field
and returns a fixed reply. Both endpoints use the same response envelope:

```json
{
  "ok": true,
  "data": {},
  "error": null
}
```

Errors use the inverse form: `ok` is `false`, `data` is `null`, and `error`
contains stable `code` and `message` strings. The fixed-reply endpoint does not
store the message or call a model.

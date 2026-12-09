# Animora: development guide

AI explainer video generation platform. Turns a topic, prompt, document or URL into a narrated, animated explainer video.

This repository is at **M1 Slice 5**: the frontend and backend apps run independently, the frontend shows the backend connection status, and the backend connects to PostgreSQL with migrations, users sign in with Clerk, and users can create and manage projects, and the backend can generate scripts with Gemini. Video rendering is not implemented yet. See `docs/development-checklist.md` for the status of each item.

## Layout

```text
Animora/
├── backend/    FastAPI app (Python 3.11+)
├── frontend/   Next.js app (TypeScript, Tailwind CSS)
├── docs/       Development checklist and notes
└── README.md
```

## Prerequisites

- Python 3.11 or newer
- Node.js LTS and npm (tested with Node v26.10.0 and npm 11.19.1)

## Backend setup

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env        # optional; defaults work for local development
```

Run the API (port 8000):

```bash
watchfiles --filter python "uvicorn app.main:app --port 8000" app  # restarts on code changes; uvicorn --reload hangs on Windows
```

Run the worker in a second terminal. It writes AI scripts and renders videos; without it, "Generate" and "Make video" wait forever:

```bash
watchfiles --filter python "python -m app.worker" app
```

- Health check: `curl http://localhost:8000/api/v1/health`
- Swagger UI: http://localhost:8000/docs

Run the tests:

```bash
pytest -q
```

## Frontend setup

```bash
cd frontend
npm install
cp .env.example .env.local  # optional; the default API URL is http://localhost:8000
```

Run the app (port 3000):

```bash
npm run dev
```

Other checks:

```bash
npm run lint
npm run build
```

Open http://localhost:3000. The page shows "Connected to animora-api" when the backend is running, and an error with a Retry button when it isn't.

## Configuration

| File | Variable | Purpose |
|------|----------|---------|
| `backend/.env` | `APP_ENV` | Environment name (`development`) |
| `backend/.env` | `APP_VERSION` | Version reported by the health endpoint |
| `backend/.env` | `FRONTEND_ORIGIN` | Frontend origin(s) allowed by CORS, comma-separated |
| `frontend/.env.local` | `NEXT_PUBLIC_API_BASE_URL` | Backend URL used by the browser |
| `frontend/.env.local` | `NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY` | Clerk public key for sign-in (`pk_test_...`) |
| `backend/.env` | `CLERK_FRONTEND_API_URL` | Clerk frontend API domain, used to verify sign-in tokens |
| `backend/.env` | `LLM_PROVIDER` | AI provider; `gemini` for now |
| `backend/.env` | `GEMINI_API_KEY` | Gemini API key (server only, never in frontend) |
| `backend/.env` | `GEMINI_MODEL` | Gemini model name (default `gemini-3.8-flash`) |
| `backend/.env` | `GEMINI_FALLBACK_MODELS` | Comma-separated fallback models, tried in order (default `gemini-3.7-flash,gemini-3.6-flash`) |
| `backend/.env` | `CLERK_SECRET_KEY` | Clerk secret key (server only; not used by Slice 3 code yet) |

`NEXT_PUBLIC_*` variables are visible in the browser. Never put secrets in them. Real `.env` files are git-ignored; only the `.env.example` templates are committed.

If the frontend runs on a port other than 3000, add its origin to `FRONTEND_ORIGIN` when starting the backend, for example:

```bash
FRONTEND_ORIGIN=http://localhost:3010 uvicorn app.main:app --port 8000
```

## Database (local PostgreSQL)

The backend uses PostgreSQL through SQLAlchemy, with Alembic for migrations. Local development uses PostgreSQL 16 from Homebrew:

```bash
brew services start postgresql@16
createdb animora_dev
createdb animora_test
cd backend && source .venv/bin/activate
alembic upgrade head        # apply migrations to DATABASE_URL
```

`DATABASE_URL` defaults to `postgresql+psycopg://localhost:5432/animora_dev`. Tests use `animora_test`. Create new migrations with `alembic revision -m "description"`.

## API (current)

| Method | Path | Response |
|--------|------|----------|
| GET | `/api/v1/health` | `{"status":"ok","service":"animora-api","version":"0.1.0"}` |
| GET | `/api/v1/health/db` | `{"status":"ok","database":"connected"}`, or 503 with `{"status":"error","database":"unavailable"}` |
| GET | `/api/v1/projects` | List your projects (add `?include_archived=true` to include archived) |
| POST | `/api/v1/projects` | Create a project (`title`, optional `topic`, settings) |
| GET | `/api/v1/projects/{id}` | Read one of your projects (404 if not yours or not found) |
| PATCH | `/api/v1/projects/{id}` | Update title, topic, settings or status (`draft`/`archived`) |
| DELETE | `/api/v1/projects/{id}` | Permanently delete one of your projects |
| POST | `/api/v1/projects/{id}/script/generate` | Generate a new script version with Gemini (422 if no topic; 429/502 with a clear message on AI errors) |
| GET | `/api/v1/projects/{id}/script` | Latest script version (404 if none yet) |
| GET | `/api/v1/projects/{id}/script/versions` | All script versions, newest first |
| GET | `/api/v1/me` | Requires `Authorization: Bearer <Clerk token>`. Returns the signed-in user's local ID and Clerk ID; 401 without a valid token |

## Troubleshooting

- **"The AI service failed" or "busy" when generating a script:** Gemini is sometimes overloaded (503/504). Wait a moment and press Generate again. The backend log shows the exact provider error.
- **Model not available (404):** Google retires model names. Set `GEMINI_MODEL` in `backend/.env` to a current Flash model.
- **"Quota exceeded" in the backend log (429 RESOURCE_EXHAUSTED):** your Google AI account has used up its limit for that model. The app tries the fallback models in `GEMINI_FALLBACK_MODELS`. Check usage and billing in Google AI Studio, or wait for the limit to reset.
- **Script takes about 40 seconds:** the first model may be busy or over quota, so the request moves to a fallback model. The whole request is capped at 90 seconds.

- **"Request failed (HTTP 503)" on the Projects page, and `CERTIFICATE_VERIFY_FAILED` in the backend log:** this Python (python.org install on macOS) can't verify HTTPS certificates, so the backend can't fetch Clerk's keys. Fix once by double-clicking `Install Certificates.command` in `/Applications/Python 3.11/`. Or start the backend with `SSL_CERT_FILE="$(python -m certifi)" uvicorn app.main:app --port 8000` after `pip install certifi` in the virtual environment.

## Known limitations

- The backend test client prints a deprecation warning about `httpx` from Starlette. It does not affect results.
- The frontend has no automated test framework yet (by decision for Slice 1). Frontend behaviour was checked with lint, build, and headless Chrome.

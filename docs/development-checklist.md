# Animora — Development Checklist

Status legend: **Implemented** (code exists) · **Tested** (actually run and passed) · **Partial** · **Not implemented**

## M0 — Foundation

### S1 — App scaffolds, health API and connectivity (current)

| Item | Status | Evidence |
|------|--------|----------|
| Backend FastAPI app and config | Implemented, Tested | `pytest`: 3 passed |
| `GET /api/v1/health` | Implemented, Tested | curl returned `{"status":"ok","service":"animora-api","version":"0.1.0"}` |
| Narrow CORS for frontend origin | Implemented, Tested | Allowed origin gets `access-control-allow-origin`; other origins are blocked (pytest) |
| Frontend Next.js app (TS, Tailwind, ESLint) | Implemented, Tested | `npm run lint` and `npm run build` pass |
| Configurable backend URL | Implemented, Tested | `NEXT_PUBLIC_API_BASE_URL`; default `http://localhost:8000` |
| Frontend calls health endpoint | Implemented, Tested | Headless Chrome DOM shows "Connected to animora-api (v0.1.0, status: ok)" |
| Connection status and error state | Implemented, Tested | Backend stopped: "Cannot reach the backend: Failed to fetch" + Retry button |
| `.env.example` files (placeholders only) | Implemented | `backend/.env.example`, `frontend/.env.example` |
| README with setup, run and test commands | Implemented | `README.md` |
| Git repository initialised | Implemented | `git init` at project root; no commits made yet |

### S2 — Database and migrations

| Item | Status | Evidence |
|------|--------|----------|
| SQLAlchemy connection and session (`get_db`) | Implemented, Tested | Live query `SELECT 1` through `get_db` (pytest) |
| Alembic migrations set up, reading `DATABASE_URL` | Implemented, Tested | `alembic upgrade head` ran on `animora_dev` |
| Baseline migration (no tables yet) | Implemented, Tested | Upgrade and downgrade pass (pytest) |
| `GET /api/v1/health/db` (200 connected, 503 unavailable) | Implemented, Tested | Live: 200 with DB up; 503 with PostgreSQL stopped; `/health` still 200 |
| Neon PostgreSQL connection | Not implemented | Needs your Neon connection string; local PostgreSQL 16 used for now |
| Application tables (projects, etc.) | Not implemented | Added in the slice that needs them (S4) |

### S3 — Clerk authentication and protected API

| Item | Status | Evidence |
|------|--------|----------|
| Backend verifies Clerk session tokens (RS256, signature, expiry, issuer) | Implemented, Tested | 7 auth tests pass: missing, garbage, expired, wrong issuer, wrong key, Clerk unreachable (503), valid |
| `users` table (Clerk ID link, one row per person) | Implemented, Tested | Migration `821e5db3cac0` applied to local dev DB and Neon; unique index on `clerk_user_id` |
| `GET /api/v1/me` (protected; creates user on first call) | Implemented, Tested | Live: 401 without token and with fake token; valid-token test confirms one user row per Clerk ID |
| Frontend sign-in / sign-out (Clerk) | Implemented, Tested | Headless Chrome signed out: Sign in shown. User signed up with email in browser: worked |
| Frontend shows signed-in user's account from `/me` | Implemented, Tested | Manual browser test by user after email sign-up: worked |
| Ownership checks on private resources | Not implemented | Needed when projects arrive (S4) |
| Clerk email / name stored locally | Not implemented | Clerk session token doesn't include email; needs a Clerk API call, deferred |

### S4 — Project CRUD and UI

| Item | Status | Evidence |
|------|--------|----------|
| `projects` table linked to `users` (owner, settings, status, timestamps) | Implemented, Tested | Migration `fe99e46bef02` applied to local dev DB and Neon |
| `POST /api/v1/projects` (create, validated) | Implemented, Tested | Pytest: defaults, valid languages/durations, 10 invalid-input cases |
| `GET /api/v1/projects` (list; archived hidden unless `include_archived=true`) | Implemented, Tested | Pytest: list contents, archive filtering |
| `GET/PATCH/DELETE /api/v1/projects/{id}` | Implemented, Tested | Pytest: read, partial update, invalid update, delete, unknown ID 404 |
| Ownership: other users get 404 on read, update, delete, and never see the project in lists | Implemented, Tested | Pytest: two-user tests |
| Auth required on all project endpoints | Implemented, Tested | Pytest and live curl: 401 without token |
| CORS allows PATCH and DELETE from the frontend | Implemented, Tested | Pytest preflight test; live preflight returns allowed methods |
| Languages: English, Hindi, Marathi | Implemented, Tested | Validation accepts `en`, `hi`, `mr` only |
| Duration: 30–180 seconds (max 3 minutes), default 90 | Implemented, Tested | Pytest: boundary values accepted, 29 and 181 rejected |
| `/projects` page: list, create form, loading/empty/error states | Implemented, Partially tested | Lint, type check, build pass; signed-out view checked in headless Chrome. Signed-in flow needs manual test |
| `/projects/[id]` page: view, rename, archive/restore, delete with confirm | Implemented, Partially tested | Build passes. Signed-in flow needs manual test |
| Persistence across refresh/reopen | Partially tested | Stored in database (Neon); to be confirmed in browser |
| Aspect ratio 9:16 and other formats | Not implemented | PRD open decision; only 16:9 for now |
| Shadcn/ui components | Not implemented | Plain Tailwind used so far |

## M1 — AI Planning

### S5 — Gemini provider and script generation

| Item | Status | Evidence |
|------|--------|----------|
| Provider-neutral LLM interface, Gemini adapter, factory via `LLM_PROVIDER` | Implemented, Tested | Gemini SDK used only in `gemini.py`; factory tests cover config |
| Structured output validated with Pydantic | Implemented, Tested | Tests: valid reply parsed; malformed and empty replies rejected |
| Retries only for transient errors (503/504/429), with backoff | Implemented, Tested | Tests: retries then success; persistent errors; bad request not retried |
| Clear error messages for rate limit and provider failure | Implemented, Tested | Tests: 429 and 502 responses; nothing saved on error |
| `script_versions` table, versions kept, newest is latest | Implemented, Tested | Migration `f4dfe5d2416f`; tests check version numbers and order |
| `POST /script/generate`, `GET /script`, `GET /script/versions` | Implemented, Tested | 61 backend tests pass, including ownership and prompt checks |
| Topic treated as untrusted; rules placed before topic | Implemented, Tested | Test: rules appear before the topic in the prompt |
| Live Gemini call returns a valid script | Implemented, Tested | Live call with `gemini-3.8-flash` returned a titled, two-section script |
| Fallback models when the main model is overloaded, retired or over quota | Implemented, Tested | Unit tests for each path; live call fell back to `gemini-3.6-flash` and returned a valid script (41 s) |
| Total request time capped at 90 seconds | Implemented, Tested | Unit test with simulated clock |
| Saved version records the model that actually answered | Implemented, Tested | Tests use fake provider; live run recorded fallback model |
| Quota of the main Google AI account | Not implemented | `gemini-3.8-flash` and `gemini-3.7-flash` report quota exceeded on this account; needs billing or quota check |
| Frontend "Generate script" panel | Implemented, Partially tested | Lint, type check and build pass; needs a manual browser test |
| Script editing and review | Not implemented | Planned for a later slice (FR-06) |
| Hindi and Marathi output quality | Not implemented | Needs a native-speaker review |
| Usage and cost tracking | Not implemented | Model name is stored; token counts not yet |

## M2 — Visual Proof
Not implemented (scene schemas, templates, Manim/Remotion, preview).

## M3 — Narration and Export
Not implemented (TTS, audio alignment, FFmpeg, MP4 export).

## M4 — Editing and Reliability
Not implemented (conversational edits, Celery/Redis jobs, retries).

## M5 — Hardening and Deployment
Not implemented.

## Open product decisions (from PRD section 16)
Not yet decided: export formats, languages, URL ingestion at launch, public web research, maximum duration and resolution, hosting region and retention, budget. None block Slice 1.

### S6 — UI polish (existing screens)

| Item | Status | Evidence |
|------|--------|----------|
| Project rows show language names and an "Archived" badge, with hover state | Implemented, Partially tested | Lint, type check, build pass; signed-out screen checked in headless Chrome. Signed-in list needs a manual check |
| Form inputs have visible focus rings; create form stacks on phones | Implemented, Partially tested | Build passes; desktop screenshot OK; phone layout not confirmed visually |
| Page padding smaller on phones | Implemented, Partially tested | Build passes; phone screenshot fits the screen |
| Shared design system (shadcn/ui), dark mode, full accessibility audit | Not implemented | Not needed for current screens; revisit before launch |

### S7 — Simple create flow

| Item | Status | Evidence |
|------|--------|----------|
| Home page: sign in, then "Create a video" (developer status panels removed) | Implemented, Partially tested | Build passes; signed-out home checked in headless Chrome. Signed-in view needs a manual check |
| `/create` page: one prompt box, language, length, audience and level, one button | Implemented, Partially tested | Build passes; signed-out view checked. Signed-in form needs a manual check |
| Title made automatically from the prompt (max 60 characters) | Implemented, Tested | Frontend helper; backend title limit (120) unchanged |
| Project and script created in one click; retry reuses the same project | Implemented, Partially tested | Logic in `create-video.tsx`; live run needs a manual check |
| Script shown on the same page, with "Open project" and "Create another video" | Implemented, Partially tested | Shares `ScriptView` with the project page |
| Aspect ratio and visual style choices | Not implemented | Backend only allows one value each (16:9, clean) |
| Video output (rendering, narration, MP4) | Not implemented | Planned as M2 and M3 |
| Light theme forced (dark-mode system setting made text unreadable) | Implemented, Tested | Dark-mode block removed from `globals.css` |
| Unused `CurrentUser` component removed | Implemented | No remaining imports |
| `fetchHealth` and `fetchMe` helpers in `api.ts` no longer used | Not cleaned up | Kept to avoid scope creep; remove later |

### S8 — Visual redesign (shadcn/ui, colourful, simple)

| Item | Status | Evidence |
|------|--------|----------|
| shadcn/ui set up (Base UI); Button, Card, Input, Textarea, Label, Select, Badge, Separator, Skeleton | Implemented, Tested | Lint, type check and build pass |
| One light colourful theme, brand gradient, dark mode removed | Implemented, Partially tested | Home page checked in headless Chrome; Next.js dark error style pinned in `globals.css` |
| Shared header with sign-in and navigation | Implemented, Partially tested | Signed-out header checked; signed-in header needs a manual check |
| Home: hero, "Create a video", three step cards | Implemented, Partially tested | Signed-out view checked in headless Chrome |
| Create screen: prompt card, four option selectors, one button, script result | Implemented, Partially tested | Signed-out view checked; signed-in form needs a manual check |
| Projects list as cards, empty state, loading skeletons | Implemented, Partially tested | Build passes; signed-in list needs a manual check |
| Project detail: title edit, badges, script cards, archive and delete | Implemented, Partially tested | Build passes; signed-in view needs a manual check |
| Old standalone create form removed (replaced by `/create`) | Implemented | File deleted; no imports remain |
| Phone layout | Not confirmed | Headless screenshots at phone width are cropped; check on a real phone |

<p align="center"><img src="frontend/src/app/icon.png" width="96" alt="Animora logo"></p>

<h1 align="center">Animora</h1>
<p align="center"><b>Ask anything. Understand everything visually.</b><br>
AI explainer videos from a topic, a PDF, a link or your own script, for about <b>₹1 a video</b>.</p>

![Landing page](docs/screenshots/landing.png)

## What it does

Give Animora a topic, question, PDF, link or script. It researches the facts, writes a spoken-style script,
splits it into scenes, animates each one, adds an AI voice, subtitles and sound effects, and renders a vertical
(9:16) MP4 ready for YouTube Shorts, Instagram Reels and LinkedIn.

- **Many inputs:** topic, question, PDF (up to 15 MB), web link, your own script, or voice
- **Trustworthy research:** web facts must quote their source word for word, or they are dropped
- **Knowledge base:** upload documents once and every video can cite them
- **Real visuals:** charts, timelines, maps, flow diagrams and comparisons drawn from checked data
- **Edit by chat:** "make scene 2 simpler", "use a calmer voice"; only that part changes, with undo
- **4 languages:** English, Hindi, Hinglish, Marathi, with a choice of voices for each
- **Ready to post:** captions and hashtags for each platform, plus `.srt` / `.vtt` subtitles

![Create a video](docs/screenshots/new-video.png)

## Cost per video

Measured on a real 68-second video (logs from 6 Dec 2026). The rupee figures use ₹90 to $1.

| | Today | All paid services |
|---|---|---|
| AI script (7 calls, OpenRouter) | ₹0.95 ($0.0106) | ₹0.95 |
| Voice (Gemini TTS) | free tier | ~₹1.80 |
| Rendering | own machine | ~₹1.80 (cloud server) |
| **Total** | **≈ ₹1** | **≈ ₹4.50** |

Making the same video again costs almost nothing: research, voice clips and unchanged scenes are cached.
Time: about 3 to 4 minutes per new video (1.5 min script, 30 s voice, 1 to 2 min render).

## Tech stack

| Part | Built with |
|---|---|
| Frontend | Next.js 16, React 19, Tailwind CSS 4, Clerk sign-in |
| Backend | FastAPI, SQLAlchemy, Alembic, PostgreSQL (Neon) |
| AI | OpenRouter and Gemini models, Gemini TTS (Chirp 3 HD as a fallback) |
| Video | Remotion (headless Chrome) and ffmpeg |
| Jobs | A Postgres queue (`SKIP LOCKED`) with a separate worker process |
| Storage | Google Cloud Storage |

## Run locally

```bash
# Backend (Python 3.11+, uv, ffmpeg, Node 22)
cd backend
cp .env.example .env            # fill in DATABASE_URL, Clerk, Gemini/OpenRouter keys
uv sync && uv run alembic upgrade head
uv run uvicorn app.main:app --port 8000
uv run python -m app.worker     # second terminal: writes scripts and renders videos
(cd ../renderer && npm install) # once: the video renderer the worker calls

# Frontend
cd frontend
cp .env.example .env.local      # Clerk publishable key, NEXT_PUBLIC_API_BASE_URL=http://localhost:8000
npm install && npm run dev      # http://localhost:3000
```

Tests: `cd backend && uv run --extra dev pytest -q` (needs a test Postgres, see [docs/development.md](docs/development.md)).

## Deploy

**Frontend on Vercel**
1. Import the repo, set **Root Directory** to `frontend`.
2. Add `NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY`, `CLERK_SECRET_KEY` and `NEXT_PUBLIC_API_BASE_URL` (your Render API URL).

**API and worker on Render**
1. **New → Blueprint**, pick this repo. [`render.yaml`](render.yaml) creates `animora-api` and `animora-worker`.
2. Fill in the secrets it asks for (database, Clerk, AI keys, `GCS_BUCKET`, and `FRONTEND_ORIGIN` = your Vercel URL).
3. Add a **Secret File** `gcp.json` (the Google service account key) to the `animora` environment group.

The database schema is migrated automatically before each deploy. Self-hosting with Docker and Caddy instead is
covered in [deploy/README.md](deploy/README.md).

## Docs

- [Development guide](docs/development.md): setup, configuration, troubleshooting
- [Production design](production.txt): queue, rate limits, caching, guardrails, observability
- [Test inputs](test-input/TEST-PLAN.md): a sample PDF, scripts and a manual test checklist

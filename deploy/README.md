# Deploying Animora on one server

Everything runs with Docker Compose on one Linux machine (4+ cores, 8 GB RAM is comfortable):
Caddy (HTTPS + load balancer) → frontend and API containers; worker containers render videos; Postgres is
managed (Neon). What each piece is for is explained in `production.txt` at the repository root.

## 1. One-time setup

1. **Server:** install Docker, point your domain's DNS A record at the server, open ports 80 and 443.
2. **Clerk production instance** (Clerk dashboard → switch to Production):
   - add your domain and the DNS records Clerk asks for;
   - copy the **live** keys: `pk_live_...` (publishable) and `sk_live_...` (secret);
   - the frontend API URL becomes `https://clerk.<your domain>`.
3. **Google Cloud:**
   - create a bucket for videos (e.g. `animora-videos`), not public;
   - create a service account with *Storage Object Admin* on that bucket and *Cloud Text-to-Speech User*;
     download its JSON key to `deploy/gcp-key.json` (gitignored; a service account key is what lets the
     API give out 15-minute signed download links).
4. **Database:** `alembic upgrade head` runs automatically on every deploy (the `migrate` service).
   Use Neon's *pooled* connection string. Each API process keeps up to 15 connections, so
   API_REPLICAS × API_WORKERS × 15 + WORKER_REPLICAS × 15 must stay under the pooler's limit.

## 2. Secrets (never committed)

`deploy/.env` (from `deploy/.env.example`): `DOMAIN`, `NEXT_PUBLIC_CLERK_PUBLISHABLE_KEY=pk_live_...`, replica counts.

`backend/.env.production`:

```
APP_ENV=production
FRONTEND_ORIGIN=https://<your domain>
DATABASE_URL=postgresql+psycopg://...neon pooled url...
CLERK_FRONTEND_API_URL=https://clerk.<your domain>
CLERK_SECRET_KEY=sk_live_...
GEMINI_API_KEY=...            (GEMINI_API_KEY2 / 3 optional, for more free voice quota)
OPENROUTER_API_KEY=...
STAGE_MODELS={"default": ["openai/gpt-6-luna", "gemini-3.8-flash", "gemini-3.7-flash"]}
TTS_PROVIDER=gemini
GOOGLE_CLOUD_PROJECT=...
GOOGLE_APPLICATION_CREDENTIALS=/run/secrets/gcp-key.json
GCS_BUCKET=animora-videos
DAILY_AI_BUDGET_USD=2
USER_DAILY_AI_BUDGET_USD=0.2
SENTRY_DSN=                   (optional, error tracking)
```

`frontend/.env.production`: `CLERK_SECRET_KEY=sk_live_...`

Mount the key for the backend services by adding to `x-backend` in `docker-compose.yml`:
`volumes: [media:/data/media, ./gcp-key.json:/run/secrets/gcp-key.json:ro]`.

The bucket needs a CORS rule for your domain (the browser follows the signed link):
`gcloud storage buckets update gs://animora-videos --cors-file=cors.json` with
`[{"origin": ["https://<your domain>"], "method": ["GET"], "maxAgeSeconds": 3600}]`.

## 3. Deploy and update

```
git pull
docker compose -f deploy/docker-compose.yml --env-file deploy/.env up -d --build
```

Migrations run first; running requests and renders finish before old containers stop.

Scale without code changes (edit `deploy/.env`, run the same command):
- slow pages under load → more `API_REPLICAS` / `API_WORKERS`;
- videos waiting in the queue → more `WORKER_REPLICAS` (about one CPU core each).

## 4. Check it

```
curl https://<your domain>/api/v1/health/db
docker compose -f deploy/docker-compose.yml logs -f worker
LOAD_TEST_TOKEN=<session token> uv run python backend/scripts/load_test.py https://<your domain> --auth
```

Every log line has a request or job id (`[3f2a9c1e0b7d]`, `[job-7bad76f1]`); the browser gets the same id in
the `X-Request-ID` header, so a user's error can be found in the logs.

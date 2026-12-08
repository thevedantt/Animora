# One image for the API and the worker; they differ only in the command (see deploy/docker-compose.yml).
# Build from the repository root, because the worker renders with renderer/ and the shared scene code:
#   docker build -f backend/Dockerfile -t animora-backend .
FROM node:22-bookworm-slim AS node

FROM python:3.12-slim-bookworm

COPY --from=node /usr/local/bin/node /usr/local/bin/node
COPY --from=node /usr/local/lib/node_modules /usr/local/lib/node_modules
RUN ln -s ../lib/node_modules/npm/bin/npm-cli.js /usr/local/bin/npm

# ffmpeg (audio, joins), cairo/pango (manim), the libraries headless Chrome needs (Remotion), fonts incl. Devanagari.
RUN apt-get update && apt-get install -y --no-install-recommends \
        ffmpeg build-essential pkg-config libcairo2-dev libpango1.0-dev \
        libnss3 libdbus-1-3 libatk1.0-0 libatk-bridge2.0-0 libgbm1 libasound2 libxrandr2 libxkbcommon0 \
        libxfixes3 libxcomposite1 libxdamage1 libcups2 fonts-noto-core fonts-noto-color-emoji \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Dependencies first, so code changes don't reinstall them.
COPY renderer/package.json renderer/package-lock.json renderer/
RUN cd renderer && npm ci --omit=dev \
    && node --input-type=module -e "import {ensureBrowser} from '@remotion/renderer'; await ensureBrowser();"
COPY backend/pyproject.toml backend/
RUN pip install --no-cache-dir ./backend

COPY renderer/ renderer/
COPY frontend/src/features/video-templates/ frontend/src/features/video-templates/
# The shared scene code imports react; resolve it from the renderer's packages.
RUN ln -s /app/renderer/node_modules /app/frontend/node_modules
COPY templates/ templates/
COPY backend/ backend/

ENV PYTHONUNBUFFERED=1 MEDIA_DIR=/data/media
RUN useradd --create-home app && mkdir -p /data/media && chown -R app /app /data
USER app
WORKDIR /app/backend
EXPOSE 8000
# The API (PORT is set by hosts like Render). Several processes per container; the worker overrides this with `python -m app.worker`.
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --workers ${API_WORKERS:-2} --proxy-headers --forwarded-allow-ips='*' --timeout-graceful-shutdown 30"]

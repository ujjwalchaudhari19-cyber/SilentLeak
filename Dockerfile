FROM node:22-bookworm-slim AS web
WORKDIR /app/frontend
COPY frontend/package*.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
COPY backend/shreeyash/engine/demo_data.csv /app/backend/shreeyash/engine/
ARG VITE_FIREBASE_API_KEY
ARG VITE_FIREBASE_AUTH_DOMAIN
ARG VITE_FIREBASE_PROJECT_ID
ARG VITE_FIREBASE_APP_ID
ARG VITE_FIREBASE_MESSAGING_SENDER_ID
RUN node -e "for(const k of ['API_KEY','AUTH_DOMAIN','PROJECT_ID','APP_ID','MESSAGING_SENDER_ID']) if(!process.env['VITE_FIREBASE_'+k]) throw Error('Missing Firebase '+k)" && npm run build

FROM python:3.13-slim-bookworm
WORKDIR /app
COPY backend/ujjwal/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt && pip check
COPY backend/ backend/
COPY --from=web /app/frontend/dist frontend/dist
ARG VITE_FIREBASE_PROJECT_ID
ENV SILENTLEAK_ENV=production SILENTLEAK_DATA_DIR=/data \
    FIREBASE_PROJECT_ID=${VITE_FIREBASE_PROJECT_ID} \
    SILENTLEAK_CHECK_REVOKED=false \
    PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 OPENBLAS_NUM_THREADS=1
RUN mkdir /data && chown 10001:10001 /data
USER 10001:10001
VOLUME /data
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s CMD python -c "import os, urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.getenv(\"PORT\",\"8000\")}/healthz',timeout=4)"
CMD ["sh","-c","exec python -m uvicorn backend.ujjwal.production:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1 --limit-concurrency 32 --no-access-log"]

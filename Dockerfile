FROM python:3.11-slim

WORKDIR /app

# build-essential covers native deps some transitive packages (e.g. chromadb) need to compile.
RUN apt-get update \
    && apt-get install -y --no-install-recommends build-essential \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app/ ./app/
COPY data/policies/ ./data/policies/

# Phase 14 Part 4: run as a non-root user. The app writes its own SQLite DB
# and ChromaDB persistence under ./data/ at runtime (not just the read-only
# policies/ copied above), so this user needs to own the whole directory
# tree, not just have it added on top afterward. --no-create-home means
# there's no /home/appuser -- sentence-transformers otherwise tries to
# download/cache the embedding model to ~/.cache/huggingface on first run
# and hits a PermissionError with no home directory to write to, so HF_HOME
# is pinned to an explicitly-owned path under /app instead.
RUN groupadd --gid 1000 appuser \
    && useradd --uid 1000 --gid appuser --no-create-home --shell /usr/sbin/nologin appuser \
    && mkdir -p /app/data/chromadb /app/.cache/huggingface \
    && chown -R appuser:appuser /app

ENV HF_HOME=/app/.cache/huggingface

USER appuser

ENV PYTHONUNBUFFERED=1

EXPOSE 8000

# Phase 9 (ECS): app/db.py wants one DATABASE_URL, but RDS's AWS-managed
# master password can only be injected via ECS "secrets" as a separate
# DB_PASSWORD env var -- Terraform itself never sees the plaintext to
# assemble the full connection string at plan/apply time. This assembles
# it from parts at container startup instead. A no-op locally: DB_HOST is
# never set outside ECS, so `docker run` behaves exactly as before
# (DATABASE_URL stays unset, app/db.py falls back to SQLite).
CMD ["sh", "-c", "if [ -n \"$DB_HOST\" ]; then export DATABASE_URL=\"postgres://${DB_USER}:${DB_PASSWORD}@${DB_HOST}:${DB_PORT}/${DB_NAME}\"; fi; exec uvicorn app.main:app --host 0.0.0.0 --port 8000"]

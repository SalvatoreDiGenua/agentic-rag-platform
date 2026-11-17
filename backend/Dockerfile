# syntax=docker/dockerfile:1
FROM python:3.13-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    HOME=/home/appuser \
    HF_HOME=/home/appuser/.cache/huggingface

# libgomp is required by ONNX Runtime / FastEmbed on slim Linux images.
RUN apt-get update \
    && apt-get install -y --no-install-recommends libgomp1 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt ./

# The repository's requirements.txt is UTF-16 (as in backend-checks.yml).
# Exclude Windows-only dependencies before installing into Linux.
RUN python -c 'from pathlib import Path; lines = Path("requirements.txt").read_text(encoding="utf-16").splitlines(); kept = [line for line in lines if not line.startswith(("pywin32==", "win32_setctime=="))]; Path("/tmp/requirements-linux.txt").write_text(chr(10).join(kept) + chr(10))' \
    && python -m pip install --no-cache-dir -r /tmp/requirements-linux.txt

RUN useradd --create-home --uid 10001 appuser \
    && mkdir -p /home/appuser/.cache \
    && chown -R appuser:appuser /home/appuser/.cache

COPY --chown=appuser:appuser app/ ./app/
COPY --chown=appuser:appuser migrations/ ./migrations/

USER appuser

EXPOSE 8000

# Runs the idempotent check on EVERY container start; DDL executes only
# when the pgvector extension or ORM tables are missing.
# docker-compose.yml waits for PostgreSQL to be healthy first.
# Existing unversioned installations must explicitly adopt the baseline first;
# see backend/README.md. Startup never stamps an existing database implicitly.
CMD ["sh", "-c", "python -m app.database.migrations && exec uvicorn app.main:app --host 0.0.0.0 --port 8000"]

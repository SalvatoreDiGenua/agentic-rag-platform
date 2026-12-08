# syntax=docker/dockerfile:1

# L'immagine runtime installa le dipendenze dal lockfile ed esegue FastAPI con un utente dedicato.
FROM ghcr.io/astral-sh/uv:0.9.26 AS uv
FROM python:3.13-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    HOME=/home/appuser \
    HF_HOME=/home/appuser/.cache/huggingface \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    PATH=/opt/venv/bin:$PATH

WORKDIR /app

COPY pyproject.toml uv.lock ./
RUN --mount=from=uv,source=/uv,target=/bin/uv \
    uv sync --locked --python /usr/local/bin/python --no-dev --no-cache

ARG INSTALL_ONTOLOGY_SHACL=1
COPY benchmarks/requirements-ontology-eval.txt /tmp/requirements-ontology-eval.txt
RUN --mount=from=uv,source=/uv,target=/bin/uv \
    if [ "$INSTALL_ONTOLOGY_SHACL" = "1" ]; then \
        uv pip install --python /opt/venv/bin/python --no-deps --no-cache \
            -r /tmp/requirements-ontology-eval.txt; \
    fi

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

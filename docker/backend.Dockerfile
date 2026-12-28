# API, worker and migrations share this image. Build context: backend/.
# Works with the classic builder too, so no BuildKit-only instructions.
ARG PYTHON=python:3.13-slim-bookworm

# The pinned local E5 model for memory search. install_embeddings.py checks hashes.
FROM ${PYTHON} AS embeddings
RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates curl \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY install_embeddings.py ./
RUN python install_embeddings.py

# Dependencies come only from uv.lock.
FROM ${PYTHON} AS deps
COPY --from=ghcr.io/astral-sh/uv:0.11.19 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/app/.venv
WORKDIR /app
COPY pyproject.toml uv.lock .python-version ./
RUN uv sync --locked --no-dev --no-install-project

FROM ${PYTHON}
RUN useradd --system --create-home --shell /usr/sbin/nologin pingai
WORKDIR /app
COPY --from=deps /app/.venv /app/.venv
COPY --from=embeddings /app/.local/e5 /app/.local/e5
COPY app ./app
COPY migrations ./migrations
ENV PATH=/app/.venv/bin:$PATH \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1
# A checkout under umask 077 can contain owner-only source and migration files.
RUN chmod -R a+rX app migrations
USER pingai
RUN python -c "import app.database" && test -r migrations/001_workspace.sql
# Loopback only: the web container shares this network namespace and is the
# single entry point. The API rejects workspace requests from other addresses.
CMD ["uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8000"]

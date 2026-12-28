.PHONY: setup up down logs ps install check api web worker smoke db db-test

# Docker Compose v2 plugin, or the standalone docker-compose binary.
COMPOSE ?= $(shell docker compose version >/dev/null 2>&1 && echo "docker compose" || echo docker-compose)
# The root .env also configures `make api` and `make worker` when it exists.
ENV_FILE = $(if $(wildcard .env),--env-file ../.env)

# --- Deploy with Docker Compose ---

setup:
	python3 scripts/setup.py

.env:
	python3 scripts/setup.py

up: .env
	$(COMPOSE) up -d --build
	@echo "PingAI is starting at http://localhost:$$(sed -n 's/^WEB_PORT=\([0-9][0-9]*\).*/\1/p' .env | grep . || echo 3000)"

down:
	$(COMPOSE) down

logs:
	$(COMPOSE) logs -f --tail=100

ps:
	$(COMPOSE) ps

# --- Develop without containers for the app ---

install:
	cd backend && uv sync --locked
	cd frontend && npm ci --no-fund --no-audit

db:
	uv run --no-project python scripts/local-db.py

db-test:
	cd backend && PINGAI_TEST_DB=1 uv run --locked pytest -q tests/*/test_*_db.py

api:
	cd backend && uv run --locked $(ENV_FILE) uvicorn app.main:app --reload --port 8000

worker:
	cd backend && uv run --locked $(ENV_FILE) python -m app.worker

web:
	cd frontend && npm run dev

check:
	cd backend && uv run --locked ruff check . && uv run --locked ruff format --check .
	cd backend && uv run --locked pytest -q
	cd frontend && npm run check && npm run build

smoke:
	uv run --no-project python scripts/smoke.py

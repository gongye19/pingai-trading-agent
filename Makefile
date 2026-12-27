.PHONY: install check api web smoke db db-test

install:
	cd backend && uv sync --locked
	cd frontend && npm ci --no-fund --no-audit

db:
	python3 scripts/local-db.py

db-test:
	cd backend && PINGAI_TEST_DB=1 uv run --locked pytest -q tests/*/test_*_db.py

api:
	cd backend && uv run --locked uvicorn app.main:app --reload --port 8000

web:
	cd frontend && npm run dev

check:
	cd backend && uv run --locked ruff check . && uv run --locked ruff format --check .
	cd backend && uv run --locked pytest -q
	cd frontend && npm run check && npm run build

smoke:
	python3 scripts/smoke.py

.PHONY: worker
worker:
	cd backend && uv run --locked python -m app.worker

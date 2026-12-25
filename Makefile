.PHONY: install check api web smoke

install:
	cd backend && uv sync --locked
	cd frontend && npm ci --no-fund --no-audit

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

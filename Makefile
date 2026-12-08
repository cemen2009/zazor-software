.PHONY: dev test lint fmt typecheck migrate db-up openapi

dev:
	cd backend && uv run uvicorn app.main:create_app --factory --reload --host 0.0.0.0 --port 8000

test:
	cd backend && uv run pytest

lint:
	cd backend && uv run ruff check .

fmt:
	cd backend && uv run ruff format .

typecheck:
	cd backend && uv run mypy --strict app

migrate:
	cd backend && uv run alembic upgrade head

db-up:
	docker compose up -d db

openapi:
	curl --fail --silent --show-error http://localhost:8000/api/v1/openapi.json --output backend/openapi.json
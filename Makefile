.PHONY: help up down build logs migrate revision test fmt lint smoke clean

help:
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "%-20s %s\n", $$1, $$2}'

up: ## Start the full stack (api + postgres + minio)
	docker compose up -d --build

down: ## Stop and remove all containers
	docker compose down

build: ## Build the api image
	docker compose build api

logs: ## Tail api logs
	docker compose logs -f api

migrate: ## Run alembic migrations to head inside the api container
	docker compose run --rm api alembic upgrade head

revision: ## Create a new alembic revision: make revision name=description
	docker compose run --rm api alembic revision --autogenerate -m "$(name)"

test: ## Run pytest
	uv run pytest -q

fmt: ## Format with ruff
	uv run ruff format .
	uv run ruff check --fix .

lint: ## Lint with ruff and mypy
	uv run ruff check .
	uv run mypy app

smoke: ## Run end-to-end smoke against local stack
	./scripts/smoke.sh

clean: ## Stop containers and remove volumes
	docker compose down -v

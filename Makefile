.PHONY: setup migrate seed test lint run down logs schema

COMPOSE := docker compose

setup:
	@if [ ! -f .env ]; then cp .env.example .env && echo "Created .env from .env.example — replace CHANGE_ME values before starting."; fi
	$(COMPOSE) build

run:
	$(COMPOSE) up -d --build

down:
	$(COMPOSE) down

logs:
	$(COMPOSE) logs -f --tail=100

migrate:
	$(COMPOSE) exec backend python manage.py migrate

seed:
	@echo "Synthetic seed command will be populated as domain modules land (Phases 2-7)."

test:
	cd backend && pytest
	cd frontend && npm test

test-local-sqlite:
	@echo "[QUICK LOCAL SQLITE FALLBACK - NOT FOR CI]"
	cd backend && USE_SQLITE_LOCAL=1 pytest -m "not postgres"
	cd frontend && npm test

lint:
	cd backend && flake8 . && bandit -r apps config -c pyproject.toml
	cd frontend && npm run lint && npm run typecheck

schema:
	cd backend && DJANGO_SETTINGS_MODULE=config.settings.test python manage.py spectacular --color --file ../docs/api/openapi.yaml --validate

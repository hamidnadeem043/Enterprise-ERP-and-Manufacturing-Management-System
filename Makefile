.PHONY: setup migrate seed demo bench-up bench-down test lint run down logs schema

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
	$(COMPOSE) exec backend python manage.py seed_demo_data

demo:
	$(COMPOSE) down -v
	$(COMPOSE) up -d --build
	@until $(COMPOSE) exec -T backend python manage.py check --database default >/dev/null 2>&1; do echo "Waiting for backend & PostgreSQL..."; sleep 2; done
	$(COMPOSE) exec -T backend python manage.py migrate
	$(COMPOSE) exec -T backend python manage.py create_initial_admin
	$(COMPOSE) exec -T backend python manage.py seed_demo_data
	$(COMPOSE) exec -T backend python manage.py seed_dev_users
	@echo "Clean demo stack ready at http://localhost:8080 (zero benchmark rows)."

bench-up:
	$(COMPOSE) -p erp-bench -f docker-compose.bench.yml up -d --build
	@until $(COMPOSE) -p erp-bench -f docker-compose.bench.yml exec -T backend python manage.py check --database default >/dev/null 2>&1; do echo "Waiting for benchmark DB..."; sleep 2; done
	$(COMPOSE) -p erp-bench -f docker-compose.bench.yml exec -T backend python manage.py migrate
	$(COMPOSE) -p erp-bench -f docker-compose.bench.yml exec -T backend python manage.py create_initial_admin

bench-down:
	$(COMPOSE) -p erp-bench -f docker-compose.bench.yml down -v

test:
	cd backend && pytest
	cd frontend && npm test

test-local-sqlite:
	@echo "[QUICK LOCAL SQLITE FALLBACK - NOT FOR CI]"
	cd backend && USE_SQLITE_LOCAL=1 pytest -m "not postgres"
	cd frontend && npm test

lint:
	cd backend && flake8 . && bandit -r apps config -c pyproject.toml --severity-level medium --confidence-level medium
	cd frontend && npm run lint && npm run typecheck

schema:
	cd backend && DJANGO_SETTINGS_MODULE=config.settings.test python manage.py spectacular --color --file ../docs/api/openapi.yaml --validate

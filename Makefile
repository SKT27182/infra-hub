# Infra Hub - developer and operator commands. Run `make` for the list.
SHELL := bash
.SHELLFLAGS := -eu -o pipefail -c
.DEFAULT_GOAL := help

# Compose files and the env file (override: ENV_FILE=.env.production make prod-up).
ENV_FILE ?= .env
# Quote the raw Make value without evaluating shell metacharacters. The helper
# also reads ENV_FILE when DATA_DIR is absent; shell/Make values take precedence.
DATA_DIR_ARG = $(if $(filter undefined,$(origin DATA_DIR)),,--value '$(subst ','"'"',$(value DATA_DIR))')
DATA_ENV = DATA_DIR=$$(python3 scripts/data_dir.py --env-file "$(ENV_FILE)" $(DATA_DIR_ARG)) || exit $$?; export DATA_DIR; mkdir -p "$$DATA_DIR" || exit $$?;
COMPOSE_DEV = $(DATA_ENV) docker compose -f infra/compose.dev.yaml --env-file $(ENV_FILE)
COMPOSE_PROD = $(DATA_ENV) docker compose -f infra/compose.prod.yaml --env-file $(ENV_FILE)
DEVCTL := python3 scripts/devctl.py
CLI := cd backend && uv run --locked python -m app.cli
CORE_SERVICES := postgres redis mongodb qdrant rustfs neo4j opensearch
ADMIN_SERVICES := pgadmin redisinsight mongo-express opensearch-dashboards

# Host services must run as the invoking user (never via sudo/root).
ifneq ($(filter dev start,$(MAKECMDGOALS)),)
ifneq ($(or $(SUDO_USER),$(filter 0,$(shell id -u))),)
$(error Do not run this target with sudo or as root; run it as your normal user)
endif
endif

.PHONY: api-types api-types-check help configure setup data-dirs up down ps infra-logs bootstrap migrate dev start stop restart status health \
	logs logs-backend logs-frontend prod-build prod-data-dirs prod-up prod-down prod-logs prod-config \
	format lint typecheck test test-integration check audit hooks pre-commit reset \
	users user-create user-password user-disable user-enable

help: ## Show this help and the service URLs
	@echo "Infra Hub - make targets"
	@echo ""
	@sed -n 's/^\([a-zA-Z_-]*\):.*## \(.*\)$$/\1|\2/p' $(MAKEFILE_LIST) | while IFS='|' read -r name text; do printf '  %-17s %s\n' "$$name" "$$text"; done
	@echo ""
	@echo "Endpoints:"
	@$(DEVCTL) urls | sed 's/^/  /'

# --- setup ---------------------------------------------------------------

configure: ## Create/update .env (generates secrets, never rotates existing values)
	python3 scripts/configure_env.py

setup: configure ## configure + install backend and frontend dependencies (locked)
	cd backend && uv sync --locked
	cd frontend && pnpm install --frozen-lockfile

# --- data services (Docker) ---------------------------------------------

data-dirs: configure
	$(COMPOSE_DEV) run --rm --no-deps data-init init

up: data-dirs ## Start the 7 data services (waits for healthy) and create the admin UIs (stopped)
	$(COMPOSE_DEV) up -d --wait --wait-timeout 300 $(CORE_SERVICES)
	$(COMPOSE_DEV) --profile admin create $(ADMIN_SERVICES)

down: ## Stop host backend/frontend and the data services (data is kept)
	$(DEVCTL) stop
	$(COMPOSE_DEV) --profile admin down --remove-orphans

ps: ## List the Infra Hub containers
	$(COMPOSE_DEV) --profile admin ps -a

infra-logs: ## Follow the data service container logs
	$(COMPOSE_DEV) --profile admin logs -f --tail=100

bootstrap: ## Wait for PostgreSQL, provision roles/database, migrate, seed the initial admin
	$(CLI) bootstrap

migrate: ## Apply database migrations (migrator role)
	$(CLI) migrate

# --- host backend + frontend --------------------------------------------

dev: ## Run backend + frontend in the foreground (Ctrl-C stops both)
	$(DEVCTL) run

start: ## Start backend + frontend in the background
	$(DEVCTL) start

stop: ## Stop the background backend + frontend
	$(DEVCTL) stop

restart: ## Restart the background backend + frontend
	$(DEVCTL) stop
	$(DEVCTL) start

status: ## Show backend/frontend process status
	$(DEVCTL) status

health: ## Backend readiness (database + Docker) and container status
	$(DEVCTL) health
	$(COMPOSE_DEV) --profile admin ps

logs: ## Follow backend and frontend logs
	@mkdir -p logs && touch logs/backend.log logs/frontend.log
	tail -n 50 -F logs/backend.log logs/frontend.log

logs-backend: ## Follow the backend log
	@mkdir -p logs && touch logs/backend.log
	tail -n 100 -F logs/backend.log

logs-frontend: ## Follow the frontend log
	@mkdir -p logs && touch logs/frontend.log
	tail -n 100 -F logs/frontend.log

# --- production stack ----------------------------------------------------

prod-build: ## Build the backend and web images
	$(COMPOSE_PROD) build

prod-data-dirs:
	$(COMPOSE_PROD) run --rm --no-deps data-init init

prod-up: prod-data-dirs ## Start the production stack (waits for healthy); stop dev first (make down)
	$(COMPOSE_PROD) up -d --wait --wait-timeout 300
	$(COMPOSE_PROD) --profile admin create $(ADMIN_SERVICES)

prod-down: ## Stop the production stack (data is kept)
	$(COMPOSE_PROD) --profile admin down --remove-orphans

prod-logs: ## Follow production container logs
	$(COMPOSE_PROD) logs -f --tail=100

prod-config: ## Validate the production compose file (prints nothing on success)
	$(COMPOSE_PROD) config --quiet

# --- quality -------------------------------------------------------------

format: ## Format backend (black) and frontend (prettier) - modifies files
	cd backend && uv run --locked black . ../scripts
	cd frontend && pnpm format

lint: ## ruff + eslint
	cd backend && uv run --locked ruff check . ../scripts
	cd frontend && pnpm lint

typecheck: ## mypy (backend + scripts) + tsc
	cd backend && uv run --locked mypy . ../scripts
	cd frontend && pnpm typecheck

test: ## Unit tests (pytest default selection + vitest)
	cd backend && uv run --locked pytest -q
	cd frontend && pnpm test

test-integration: ## Integration tests against the dev PostgreSQL (needs: make up bootstrap)
	cd backend && INFRA_HUB_INTEGRATION=1 uv run --locked pytest -m integration -q

api-types: ## Regenerate frontend/src/lib/api-schema.d.ts from the backend OpenAPI schema
	@schema=$$(mktemp) && trap 'rm -f "$$schema"' EXIT && \
		(cd backend && uv run --locked python -m app.cli openapi) > "$$schema" && \
		cd frontend && OPENAPI_SCHEMA="$$schema" pnpm api:generate

api-types-check: ## Fail if the committed API types are stale (never modifies files)
	@schema=$$(mktemp) && generated=$$(mktemp) && trap 'rm -f "$$schema" "$$generated"' EXIT && \
		(cd backend && uv run --locked python -m app.cli openapi) > "$$schema" && \
		cd frontend && OPENAPI_SCHEMA="$$schema" OPENAPI_OUT="$$generated" pnpm --silent api:generate >/dev/null && \
		{ diff -q src/lib/api-schema.d.ts "$$generated" >/dev/null || \
		{ echo "frontend/src/lib/api-schema.d.ts is stale: run 'make api-types'"; exit 1; }; }

check: ## Everything CI runs; never modifies files
	cd backend && uv run --locked black --check . ../scripts
	$(MAKE) --no-print-directory api-types-check
	cd frontend && pnpm format:check
	$(MAKE) --no-print-directory lint
	$(MAKE) --no-print-directory typecheck
	$(MAKE) --no-print-directory test
	cd frontend && pnpm build

audit: ## Check locked dependencies for known vulnerabilities (needs network; not in check)
	cd backend && uv audit --locked --preview-features audit-command
	cd frontend && pnpm audit

hooks: ## Install the git pre-commit hook (pre-commit lives in the backend venv)
	uv run --locked --project backend pre-commit install --install-hooks

pre-commit: ## Run every pre-commit hook on all files
	uv run --locked --project backend pre-commit run --all-files

# --- destructive ---------------------------------------------------------

reset: ## DATA LOSS: delete only known service folders in DATA_DIR (CONFIRM=infra-hub)
	@test "$${CONFIRM:-}" = "infra-hub" || { echo "Refusing reset: set CONFIRM=infra-hub to delete service data."; exit 2; }
	$(DATA_ENV) :
	$(DEVCTL) stop
	$(COMPOSE_DEV) --profile admin down --remove-orphans
	$(COMPOSE_DEV) run --rm --no-deps data-init reset

# --- accounts ------------------------------------------------------------

users: ## List Infra Hub accounts
	$(CLI) list-users

user-create: ## Create an account: make user-create EMAIL=a@b.co NAME="Ada"
	@test -n "$(EMAIL)" -a -n "$(NAME)" || { echo "usage: make user-create EMAIL=... NAME=..."; exit 2; }
	$(CLI) create-user --email "$(EMAIL)" --name "$(NAME)"

user-password: ## Set a password (revokes sessions): make user-password EMAIL=a@b.co
	@test -n "$(EMAIL)" || { echo "usage: make user-password EMAIL=..."; exit 2; }
	$(CLI) set-password --email "$(EMAIL)"

user-disable: ## Disable an account (never the last active one): make user-disable EMAIL=a@b.co
	@test -n "$(EMAIL)" || { echo "usage: make user-disable EMAIL=..."; exit 2; }
	$(CLI) disable --email "$(EMAIL)"

user-enable: ## Re-enable an account: make user-enable EMAIL=a@b.co
	@test -n "$(EMAIL)" || { echo "usage: make user-enable EMAIL=..."; exit 2; }
	$(CLI) enable --email "$(EMAIL)"

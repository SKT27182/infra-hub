# AGENTS.md

## General

- Keep changes small and focused
- Follow existing patterns
- Do not introduce new tools or dependencies without justification
- Update tests when behavior changes
- Prefer readability over cleverness
- Avoid breaking backward compatibility unless explicitly required
- All code must be deterministic and reproducible

---

## Security & Safety

- Never commit secrets, API keys, tokens, or credentials
- Use environment variables for configuration
- Validate all external inputs
- Avoid unsafe functions (`eval`, `exec`, shell=True)
- Sanitize user input for APIs and databases
- Follow principle of least privilege

---

## Python Agents

### Tooling

- **Package manager:** `uv`
- **Formatter:** `black` (default settings)
- **Linter:** `ruff` or `flake8` (if present in project)
- **Type checker:** `mypy`

### Code Rules

- Use **type hints** for all code
- Use the standard `logging` module (no `print()`)
- Prefer explicit error handling
- Avoid broad `except Exception`
- Functions must be small and single-purpose
- Use dataclasses or pydantic models for structured data

### Logging

- Use structured logs (JSON or consistent format)
- Log at appropriate levels: debug, info, warning, error, critical
- Do not log secrets or personal data

### Testing

- Use `pytest`
- Each feature must include tests
- Tests must be deterministic
- Prefer unit tests over integration tests unless required
- Target ≥80% coverage when possible

---

## Frontend Agents

### Tooling

- **Package manager:** `pnpm`
- **Build tool:** `Vite`
- **UI:** `shadcn/ui`
- **Formatter:** `prettier`

### Language & Style

- **TypeScript:** `strict: true`
- No `any` unless explicitly justified
- Single quotes
- No semicolons
- Prefer interfaces and union types
- Avoid implicit `any`

### Patterns

- Functional components and hooks only
- Prefer functional and immutable patterns
- Avoid class-based React components
- Use controlled components for forms
- Prefer composition over inheritance

### State & Data

- Avoid global state unless required
- Handle loading and error states explicitly
- No silent failures

---

## API & Schema Conventions

- All APIs must be versioned
- Use OpenAPI / schema definitions if applicable
- Validate request and response payloads
- Return meaningful error messages
- Never expose stack traces to frontend

---

## Documentation

- Public functions must have docstrings
- Complex logic must be commented
- README must be updated if behavior changes
- Provide usage examples when adding features

---

## Performance & Resource Usage

- Avoid unnecessary loops and API calls
- Cache expensive operations where applicable
- Do not block event loops
- Avoid memory leaks and unbounded data growth

---

## Environment & Configuration

- Use `.env` for configuration
- Never hardcode environment-specific values
- Provide `.env.example` for required variables
- Config must be validated at startup

---

## Version Control

- Clear, descriptive commit messages
- Do not commit secrets or build artifacts
- Use feature branches
- Squash commits when merging
- Reference issues or tickets when applicable

---

## CI / Quality Gates

- All tests must pass before merge
- Type checks must pass
- Build must succeed

---

## AI Agent Behavior

- Do not hallucinate APIs or libraries
- Ask for clarification if requirements are ambiguous
- Never remove functionality unless instructed
- Preserve backward compatibility
- Prefer minimal diffs

---

## Project: Infra Hub

Shared data services (PostgreSQL, Redis, MongoDB, Qdrant, RustFS, Neo4j, OpenSearch) in Docker, managed by a FastAPI backend and a React dashboard. The rules above apply; these are the project specifics.

### Layout

- [backend/app/](backend/app/): app setup, Settings, CLI, routers, [auth/](backend/app/auth/), database code, errors and shared [schemas.py](backend/app/schemas.py).
- [backend/app/services/](backend/app/services/): one folder per service with [adapter.py](backend/app/services/qdrant/adapter.py) and [schemas.py](backend/app/services/qdrant/schemas.py) (Qdrant shown); shared base, registry, overview, admin access and [responses.py](backend/app/services/responses.py) response unions.
- [backend/tests/](backend/tests/): shared tests, auth tests and service tests grouped by name (see [services/qdrant/](backend/tests/services/qdrant/)).
- [frontend/src/](frontend/src/): shared pages, hooks and library code; each service folder holds its pages and helpers (see [services/qdrant/](frontend/src/services/qdrant/)); [components/service-page/](frontend/src/components/service-page/) holds shared service-page components and [components/rack/](frontend/src/components/rack/) holds the dashboard rack.
- `infra/`: compose files (`services`, `dev`, `prod`), Dockerfiles, Caddyfile, socket-proxy HAProxy config
- `scripts/`: `configure_env.py` (creates `.env`), `devctl.py` (host processes); stdlib only

### Adding a service

Follow [Adding a service](docs/ADDING_A_SERVICE.md) for the configuration, backend, frontend and test checklist.

### Commands

- `make help` lists targets. Run `make check` before finishing; it never modifies files.
- Run `make test-integration` (needs `make up bootstrap`) when touching adapters or the database layer.
- Run `make api-types` after changing backend schemas or routes; `make check` fails on stale `api-schema.d.ts`. Never edit that file by hand.
- Dependencies are locked: `uv sync --locked`, `pnpm install --frozen-lockfile`.

### Configuration

- Never read, print or edit `.env` files. Use `.env.example` for names and defaults.
- A new variable goes into `.env.example` and the compose files that need it. Add backend variables to `Settings` (`app/config.py`); operator-only variables such as `DATA_DIR` stay in the host tooling. Secrets must also be added to `GENERATED_KEYS` in `scripts/configure_env.py`.
- `.env` syntax is a restricted dotenv subset; `$` is forbidden in values.
- `SERVICE_BIND_HOST` must stay loopback (OpenSearch and Mongo Express run without auth).

### Database

- Models live in `app/db`. Schema changes need an Alembic migration (`uv run alembic revision --autogenerate`), reviewed by hand; `alembic check` must pass.
- Migrations run with the migrator role through `make migrate` or `make bootstrap`, never at app start. The API uses the limited app role.

### API

- All routes are under `/api/v2`, with Pydantic request and response models.
- Raise typed domain errors from `app/errors.py`; the app turns them into the v2 error envelope. Never log or return driver messages, stack traces or secrets.
- Use 201 for creates, 204 for empty-body success (delete, logout).

### Auth

- One account kind: every active user is an administrator. JWT bearer, HS256 fixed server-side, `token_version` revocation, Argon2id.
- Accounts are managed only through the CLI. Do not add signup or user-management endpoints or UI.
- Login throttling is per process, so production runs one uvicorn worker.

### Docker access

- The production API reaches Docker only through `docker-socket-proxy`. A new Docker API call must be allowed in the proxy environment in `infra/compose.prod.yaml` and in the allow-list in `infra/docker-socket-proxy.haproxy.cfg`, with a test in `test_compose_policy.py`.
- Dev and prod share the Compose project and host `DATA_DIR`; never run both. Persist data with long-syntax binds under `DATA_DIR` (empty defaults to repo-root `data/`). Add each folder and its image-verified UID/GID/mode to `data-init`; every stateful service must wait for its successful completion.

### Frontend

- Use the generated API types; do not hand-write response shapes.
- Reuse shared components (`ConfirmDialog`, `CopyField`, `DataTable`, `EmptyState`, `ErrorState`, `StatusLamp`, ...) and the design tokens in `src/index.css` (the "rack panel" look: panels, lamps, IBM Plex).
- Sentence-case copy. No `window.confirm`, `window.alert` or `window.open`; use `ConfirmDialog` and `ExternalLink`.
- The auth token lives in `sessionStorage` only.

### Testing

- Tests are deterministic and need no network beyond the dev stack. Slow or live tests carry the `integration` marker (`INFRA_HUB_INTEGRATION=1`).
- Integration and UI tests create resources prefixed `ih_test_` / `ih_ui_` and always remove them.

### Commits

- Format `type(scope): subject`, subject at most 50 characters.
- Types: `chore`, `docs`, `feat`, `fix`, `refactor`, `style`, `test`. Scopes: `backend`, `frontend`, `infra`, `general`.

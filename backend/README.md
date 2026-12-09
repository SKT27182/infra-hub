# Infra Hub backend

FastAPI service (`/api/v2`) that reports on and controls the shared data services. Python 3.14, managed with `uv`. Setup, configuration and operations are in the [root README](../README.md).

## Layout

| Path | Contents |
|---|---|
| `app/main.py` | App factory, middleware, error envelope |
| `app/config.py` | `Settings` loaded from the root `.env` |
| `app/cli.py` | `python -m app.cli`: bootstrap, migrate, accounts, `openapi` |
| `app/routers/` | `auth`, `health`, `services` endpoints |
| `app/services/` | One adapter per data service, auth, overview, registry |
| `app/db/` | SQLAlchemy models, async session, role provisioning |
| `app/infra_docker.py` | Docker client (container state and actions) |
| `alembic/` | Migrations (run by the migrator role, never at startup) |
| `tests/` | pytest; the `integration` marker needs the dev PostgreSQL |

## Checks

Run from this directory (or use `make check` at the repo root):

```bash
uv run black --check . ../scripts
uv run ruff check . ../scripts
uv run mypy . ../scripts
uv run pytest -q                                          # unit tests
INFRA_HUB_INTEGRATION=1 uv run pytest -m integration -q   # needs: make up bootstrap
uv run alembic check                                      # models match migrations
uv run python -m app.cli openapi > /dev/null              # builds the app, prints the schema
```

Add a migration with `uv run alembic revision --autogenerate -m "..."` and review it before committing.

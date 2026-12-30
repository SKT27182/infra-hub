# Infra Hub

Infra Hub runs a set of shared data services (PostgreSQL, Redis, MongoDB, Qdrant, RustFS, Neo4j, OpenSearch) in Docker once, so your other projects can reuse them instead of each starting their own. A FastAPI backend and a React dashboard show service status, start/stop containers, browse data, and display connection details. Everything binds to loopback; accounts are created from the command line.

## Services

| Service | Purpose | Host port variable (default) | Admin UI |
|---|---|---|---|
| PostgreSQL 18 | Relational data (also Infra Hub's own `infra_hub` database) | `POSTGRES_PORT` (54321) | pgAdmin, `PGADMIN_PORT` (5050) |
| Redis 8 | Cache, queues, pub/sub | `REDIS_PORT` (63791) | RedisInsight, `REDISINSIGHT_PORT` (5540) |
| MongoDB 8 | Documents | `MONGO_PORT` (27018) | Mongo Express, `MONGO_EXPRESS_PORT` (8081) |
| Qdrant | Vector search | `QDRANT_HTTP_PORT` (6333), `QDRANT_GRPC_PORT` (6334) | built in (`/dashboard`) |
| RustFS | S3-compatible object storage | `RUSTFS_API_PORT` (9000), `RUSTFS_CONSOLE_PORT` (9001) | built in (`/rustfs/console/`) |
| Neo4j | Graph data | `NEO4J_HTTP_PORT` (7474), `NEO4J_BOLT_PORT` (7687) | Neo4j Browser (HTTP port) |
| OpenSearch 3 | Full-text search, analytics | `OPENSEARCH_PORT` (9200) | OpenSearch Dashboards, `OPENSEARCH_DASHBOARDS_PORT` (5601) |

pgAdmin, RedisInsight, Mongo Express and OpenSearch Dashboards are separate containers. `make up` creates them stopped; start and stop them from the Services page of the dashboard (or the service's page).

## Prerequisites

| Tool | Version | Notes |
|---|---|---|
| Docker | OrbStack or Docker Desktop | Give the Docker VM at least 6 GiB of memory (OpenSearch and Neo4j are the heavy ones). |
| uv | current | Installs Python for you. |
| Python | 3.14 | Pinned in `.python-version`; `uv` fetches it. |
| Node | 26 | Pinned in `.nvmrc`. |
| pnpm | 12.26.0 | Pinned in `frontend/package.json`. Node 25+ ships without corepack, so install it explicitly: `npm install -g pnpm@12.26.0`. |

## First run

```bash
make setup       # create .env (generates secrets), install backend and frontend dependencies
make up          # start the 7 data services and wait until they are healthy
make bootstrap   # create database roles, run migrations, seed the first admin
make dev         # backend + frontend in the foreground (Ctrl-C stops both)
```

`make help` lists every target and the local URLs. The dashboard is at `http://127.0.0.1:5143`. Sign in with `INITIAL_ADMIN_EMAIL` and `INITIAL_ADMIN_PASSWORD` from `.env` (both are generated or defaulted by `make setup`). Run these as your normal user, never with `sudo`.

## Configuration

All configuration lives in one root `.env`, created by `make configure` (also run by `make setup` and `make up`) from `.env.example`.

| Variable | Default | Meaning |
| --- | --- | --- |
| `DATA_DIR` | Empty (`./data`) | Host directory for persistent data. Relative paths resolve against the repository root when using Make. Shell/Make values override the selected `ENV_FILE`. |

For example, `DATA_DIR=/srv/infra-hub make up` uses `/srv/infra-hub`. Use the same value for dev, prod, backup and reset. Make validates and exports an absolute path before every Compose command, then creates the parent as the invoking user. It refuses `/`, your home, the repo root, source directories (`backend`, `frontend`, `infra`, `scripts`), and paths containing whitespace, `:` or `$`, including symlink aliases. The default `/data/` directory is gitignored and outside all build/check contexts. Custom locations should also be outside source directories and version control.

`data-init` runs once as root without networking and prepares the service folders before the data services start. Service bind mounts refuse automatic source creation, preventing Docker from silently making root-owned directories; because Compose creates service containers before running `depends_on`, use `make up` / `make prod-up`, or run `data-init` before `docker compose ... up` on a fresh `DATA_DIR`:

```bash
export DATA_DIR="$(python3 scripts/data_dir.py)"
mkdir -p "$DATA_DIR"
docker compose -f infra/compose.dev.yaml --env-file .env run --rm --no-deps data-init init
docker compose -f infra/compose.dev.yaml --env-file .env up -d --wait
```

With no interpolation value, Compose's `${DATA_DIR:-../data}` fallback resolves to the repo's `data/`, relative to `infra/`. With a custom relative value, use Make or the helper above. Direct Compose does not run the host validator.


- It fills missing values with the template default and generates a random value for every empty secret. It never rotates an existing value and writes the file atomically with mode 0600.
- Custom keys you add are kept. Syntax is a small dotenv subset: `KEY=value`, single quotes for values with spaces, and no `$` anywhere.
- Real process environment variables override `.env`.
- `.env` is never committed. `.env.example` documents every variable.

| Group | Variables |
|---|---|
| General | `ENVIRONMENT`, `LOG_LEVEL`, `API_HOST`/`API_PORT`, `WEB_HOST`/`WEB_PORT`, `WEB_ALLOWED_HOSTS`, `CORS_ORIGINS`, `PROD_WEB_PORT` |
| Addressing | `SERVICE_PUBLIC_HOST` (shown in connection strings), `SERVICE_BIND_HOST` (must be loopback), `SERVICE_NETWORK` (`host` or `compose`), `SERVICE_REQUEST_TIMEOUT_SECONDS` |
| Authentication | `JWT_SECRET`, `JWT_ISSUER`, `JWT_AUDIENCE`, `ACCESS_TOKEN_MINUTES`, `INITIAL_ADMIN_EMAIL`, `INITIAL_ADMIN_PASSWORD` |
| Infra Hub database | `INFRA_HUB_DB_*` (name, migrator and app role users/passwords), `DB_POOL_SIZE`, `DB_MAX_OVERFLOW` |
| Per service | `POSTGRES_*`, `PGADMIN_*`, `REDIS_*`, `MONGO_*`, `QDRANT_*`, `RUSTFS_*`, `NEO4J_*`, `OPENSEARCH_*` (credentials and ports) |

Rotation and backups:

- Changing `JWT_SECRET` signs everyone out.
- The initial admin is created once. Changing `INITIAL_ADMIN_PASSWORD` later does nothing; use `make user-password`.
- Data services read their passwords only when their data directory is first initialised. Changing a database password in `.env` afterwards does not change it inside the service: change it in the service as well (for example `ALTER ROLE`), or reset the data with `make reset CONFIRM=infra-hub`.
- Back up `.env` with your other secrets. Losing it means losing the credentials for existing data.

## Connecting other projects

Open a service in the dashboard and use its Connect tab: it shows the host, port, connection string and the variable names that hold the credentials (for example `POSTGRES_PASSWORD`, `REDIS_PASSWORD`, `QDRANT_API_KEY`, `RUSTFS_ACCESS_KEY`/`RUSTFS_SECRET_KEY`, `NEO4J_PASSWORD`). Other projects connect to the host ports above on `127.0.0.1` and copy the credentials into their own `.env`.

Service credentials were regenerated by the upgrade to this layout. Projects that used the old credentials must be updated (see `docs/UPGRADING.md`).

## Accounts

There is one kind of account: every active user is an administrator. There is no user-management UI; manage accounts from the CLI (requires `make up bootstrap`).

```bash
make users                                            # list accounts
make user-create EMAIL=ada@example.com NAME="Ada"     # prompts for the password twice
make user-password EMAIL=ada@example.com              # set a password, revokes the user's sessions
make user-disable EMAIL=ada@example.com               # refuses to disable the last active user
make user-enable EMAIL=ada@example.com
```

For scripts, `cd backend && uv run python -m app.cli create-user --email … --name … --password-stdin` reads the password from stdin. Passwords are never echoed or logged.

Login returns a JWT (HS256, signed server-side only). The browser keeps it in `sessionStorage`. Logging out, changing a password, or disabling an account revokes all of that user's sessions. Failed logins are throttled per process, which is one reason production runs a single uvicorn worker.

## Database and migrations

Infra Hub stores its own accounts in the `infra_hub` database inside the managed PostgreSQL, using two roles: a migrator role (owns the schema, used only for migrations and bootstrap) and an app role (limited to the data the API needs). `make bootstrap` provisions both, applies migrations and seeds the first admin; running it again changes nothing.

```bash
make migrate                       # apply pending migrations (migrator role)
cd backend && uv run alembic revision --autogenerate -m "describe the change"
cd backend && uv run alembic check # models and migrations agree
```

Always review a generated migration before committing it. The API never migrates on startup; run `make migrate` (or `make bootstrap`) after pulling new migrations.

`make reset CONFIRM=infra-hub` stops Infra Hub and deletes only its known service folders inside the validated `DATA_DIR`. It preserves `DATA_DIR` itself, unrelated folders and old Docker volumes. Without the exact `CONFIRM` value it refuses before stopping anything.

## Development

```bash
make dev        # foreground, Ctrl-C stops both
make start      # background; PID identity files in .run/, logs in logs/
make stop
make restart
make status
make health     # backend readiness (database + Docker) and container status
make logs       # also: logs-backend, logs-frontend, infra-logs
make down       # stop host services and data services (data is kept)
```

Interactive API docs are at `http://127.0.0.1:8888/api/v2/docs` and only exist when `ENVIRONMENT=development`. Health endpoints: `/api/v2/health/live` and `/api/v2/health/ready`.

## Quality

```bash
make check             # format check, API-types check, lint, typecheck, unit tests, frontend build (modifies nothing)
make format            # black + prettier (modifies files)
make hooks             # install the git pre-commit hook
make pre-commit        # run every hook on all files
make audit             # known vulnerabilities in locked dependencies (needs network; not part of make check)
make test-integration  # tests against the live dev PostgreSQL (needs make up bootstrap)
make api-types         # regenerate frontend/src/lib/api-schema.d.ts after changing backend schemas
```

`make check` fails when the generated API types are stale. Run `make audit` after changing dependencies and before a release.

CI runs on pushes to `main` and on pull requests into `main`. Dependabot opens monthly update pull requests; major versions of the data services are excluded because they can need a data migration. When it updates Black, set the same version in `.pre-commit-config.yaml`.

## Production

The production stack adds the API, a one-shot bootstrap job, a Docker socket proxy and a Caddy `web` container to the same data services.

```bash
make prod-config    # validate the compose file
make prod-build     # build the api and web images
make down           # stop dev first: dev and prod share one project name and DATA_DIR
make prod-up        # start and wait until healthy; web listens on PROD_WEB_PORT (8080)
make prod-logs
make prod-down
```

- Keep production values in an untracked file and select it: `ENV_FILE=.env.production make prod-up` (the same variable works for every `prod-*` target).
- The API never touches the Docker socket. It talks to `docker-socket-proxy`, whose HAProxy allow-list (`infra/docker-socket-proxy.haproxy.cfg`) only permits listing, inspecting, reading logs/stats and start/stop/restart of containers. Create, exec and delete are denied.
- Run one uvicorn worker (the image does); login throttling is per process.
- The stack binds loopback only. Use the private VM access options below. Caddy sets security headers and a Content-Security-Policy.
- Never run dev and prod at the same time.

### Private access on the VM

Infra Hub is never exposed to the public internet. Deploy on the VM after stopping dev with the production commands above:

```bash
make prod-build prod-up
```

Keep `SERVICE_BIND_HOST=127.0.0.1` and `PROD_WEB_PORT=8080` in the VM configuration. [Production Compose](infra/compose.prod.yaml) publishes web on `SERVICE_BIND_HOST:PROD_WEB_PORT`, so these values bind it to `127.0.0.1:8080`. The defaults are in [.env.example](.env.example). Do not publish the port on `0.0.0.0`. Do not put Infra Hub behind a public domain or public reverse proxy.

Tailscale is recommended for phones and laptops on your tailnet. On a VM already connected to the tailnet, enable Serve once:

```bash
tailscale serve --bg --https=8443 http://127.0.0.1:8080
```

Open `https://<vm-name>.<tailnet>.ts.net:8443` from a device on that tailnet. Port 443 on this VM's tailnet address is already used by another app, so Infra Hub uses 8443. Check or remove this Serve endpoint on the VM:

```bash
tailscale serve status
tailscale serve --https=8443 off
```

From a laptop, SSH port forwarding is an alternative:

```bash
ssh -L 8080:127.0.0.1:8080 <vm>
```

Keep SSH running and open `http://localhost:8080`. The Ports panel in VS Code Remote-SSH can also forward the VM's port 8080. If `PROD_WEB_PORT` changes, use that port as the Serve target and SSH destination.

No production host or origin setting needs changing for either URL. [Caddy](infra/Caddyfile) accepts both hosts and proxies the relative API path; production fixes `CORS_ORIGINS` to empty, and `WEB_ALLOWED_HOSTS` only affects Vite development and preview servers. Login uses bearer tokens in `sessionStorage`, so it also works over the SSH HTTP URL without a Secure cookie or HTTPS redirect.

Caddy replaces incoming `X-Forwarded-For` with its TCP peer address, and uvicorn trusts only Caddy; clients through these local forwards share an IP throttle bucket (the exact peer IP depends on Docker networking), while the per-email limit still applies.

These forwards cover the dashboard and its API. Separate service admin UIs and data ports need their own private forwards; the displayed connection strings and admin links use `SERVICE_PUBLIC_HOST` and each service's published port.

## Backups and restore

All persistent data lives under `DATA_DIR`; dev and production share it and must never run together. Stop the active stack before a physical backup or restore. The archive includes all service folders, MongoDB config data, Qdrant snapshots and Neo4j/RustFS logs.

```bash
export DATA_DIR="$(python3 scripts/data_dir.py)" # use --env-file for a nondefault file
make down                                    # or make prod-down
# Linux: sudo preserves numeric owners and permits reading private DB folders.
sudo tar --numeric-owner -czpf /safe/infra-hub-data.tgz -C "$DATA_DIR" .
# Restore into an empty DATA_DIR with the same pinned image versions:
mkdir -p "$DATA_DIR"
sudo tar --numeric-owner -xzpf /safe/infra-hub-data.tgz -C "$DATA_DIR"
make up bootstrap                            # or make prod-up
```

On macOS, archive with an ownership-preserving tool and verify the restored numeric owners. Docker Desktop/OrbStack file-sharing ownership behavior can differ from native Linux. Keep credentials in your separate secret backup.

The pinned images were inspected using `docker image inspect` (`Config.User` and declared volumes), `id` inside the image, and their entrypoint scripts. `data-init` applies these owners and modes only to the listed folder roots; it never recursively rewrites existing database files:

| Folder | UID | GID | Mode | Image / entrypoint behavior |
| --- | ---: | ---: | --- | --- |
| `postgres` | 999 | 999 | 0700 | Starts root, fixes PGDATA and drops to postgres; PG18 uses `18/docker` below the mount |
| `redis` | 999 | 999 | 0700 | Starts root, limited ownership repair, drops to redis |
| `mongodb`, `mongodb-configdb` | 999 | 999 | 0700 | Starts root, fixes both image-declared volumes, drops to mongodb |
| `qdrant`, `qdrant-snapshots` | 0 | 0 | 0700 | Runs root; entrypoint does not repair ownership |
| `rustfs`, `rustfs-logs` | 10001 | 10001 | 0750 | Fixed rustfs user; only best-effort chown on newly created dirs |
| `neo4j`, `neo4j-logs` | 7474 | 7474 | 0750 | Starts root, repairs mounted dirs and drops to neo4j |
| `opensearch` | 1000 | 1000 | 0750 | Fixed opensearch user; no data ownership repair |
| `pgadmin` | 5050 | 0 | 0750 | Fixed pgadmin user by default; root-only ownership repair cannot run |
| `redisinsight` | 1000 | 1000 | 0750 | Fixed node user; entrypoint only execs the command |

Recheck this table and Compose's initializer whenever an image changes. Native Linux enforces these numeric identities; macOS may display mapped host owners. Admin UI directories are prepared even while those containers are merely created and stopped.

Logical dumps remain useful for portable database backups and upgrades:

PostgreSQL (all databases, including `infra_hub`):

```bash
docker exec infra-postgres sh -c 'pg_dumpall -U "$POSTGRES_USER"' > postgres-all.sql   # backup (stdout stays on your machine)
docker exec -i infra-postgres sh -c 'psql -U "$POSTGRES_USER" -d postgres' < postgres-all.sql   # restore into a fresh server
# one database, custom format:
docker exec infra-postgres sh -c 'pg_dump -U "$POSTGRES_USER" -Fc infra_hub' > infra_hub.dump
docker exec -i infra-postgres sh -c 'pg_restore -U "$POSTGRES_USER" -d infra_hub --clean --if-exists' < infra_hub.dump
```

PostgreSQL major upgrades are not in-place: dump with the old version, start the new one with an empty `postgres` directory, then restore. See [Upgrading](docs/UPGRADING.md) for migration from named volumes; old named volumes are retained until you explicitly remove them.

## Troubleshooting

| Symptom | Fix |
|---|---|
| OpenSearch exits or restarts on Linux | `sudo sysctl -w vm.max_map_count=262144` (persist it in `/etc/sysctl.conf`). |
| Containers killed or restarting (exit 137) | The Docker VM is out of memory; raise it, or stop services you do not use. |
| Dashboard shows Docker as unavailable | The backend cannot reach Docker. Start Docker/OrbStack, then `make health`. Container controls come back by themselves. |
| Port already in use | Change the `*_PORT` variable in `.env` and `make up` again; consuming projects must use the new port. |
| `/api/v2/health/ready` returns 503 | The database is unreachable or not bootstrapped: `make ps`, then `make bootstrap`. Details are in `make logs-backend`. |
| `make setup` or `make up` complains about `.env` | Fix the reported line (names only are logged) or delete the offending custom key. |

OpenSearch and Mongo Express run without authentication and OpenSearch Dashboards sits in front of an open OpenSearch. That is acceptable only because every port is bound to loopback; `SERVICE_BIND_HOST` is refused if it is not a loopback address.

## Security model

- Data services publish ports on loopback only. Keep them private; use SSH tunnels for remote connections.
- API authentication is a JWT bearer token with server-side revocation (`token_version`); passwords use Argon2id; secrets are random and generated locally.
- Infra Hub's own tables are only touched through the limited app role. The API does hold the data services' admin credentials, because managing them is its purpose.
- Docker access goes through the socket proxy allow-list in production.
- API errors use one envelope and never include driver messages or stack traces. Logs are JSON and never contain secrets.

# Adding a service

Use Qdrant as the model for an eighth data service. Choose a stable service key and use it for configuration, registration, routes and frontend types. Follow the existing service's structure, then add the touchpoints below.

To repeat the inventory from the repository root:

```bash
git grep -il qdrant -- . ':!*.lock' ':!frontend/pnpm-lock.yaml' ':!frontend/src/lib/api-schema.d.ts'
git grep -n -i qdrant -- . ':!*.lock' ':!frontend/pnpm-lock.yaml' ':!frontend/src/lib/api-schema.d.ts'
```

Read names and defaults from [.env.example](../.env.example); never inspect or edit a real environment file as part of this checklist.

## Configuration

- [ ] Add a service section with credentials, published ports and defaults to [.env.example](../.env.example).
- [ ] Add typed settings, static service/display/container names, `CONTAINER_PORTS`, an endpoint property and any public admin URL to [backend/app/config.py](../backend/app/config.py); keep backend addresses separate from user-facing addresses.
- [ ] Add every generated secret name to `GENERATED_KEYS` in [scripts/configure_env.py](../scripts/configure_env.py).
- [ ] Add synthetic settings in [backend/tests/conftest.py](../backend/tests/conftest.py), host/Compose endpoint and public URL cases in [test_config.py](../backend/tests/test_config.py), and secret-generation cases in [test_configure_env.py](../backend/tests/test_configure_env.py).

## Infrastructure

- [ ] Add a service block, tag-and-digest-pinned image, health check, `logging: *logging`, required secrets, loopback port bindings and long-syntax `type: bind` data mounts at `${DATA_DIR:-../data}/<service>` (with `bind.create_host_path: false`) to [infra/compose.services.yaml](../infra/compose.services.yaml).
- [ ] Add any separate admin UI under the `admin` profile in [infra/compose.services.yaml](../infra/compose.services.yaml); built-in consoles such as Qdrant's need no separate container.
- [ ] Pass required API settings through `x-runtime-env` in [infra/compose.prod.yaml](../infra/compose.prod.yaml); [infra/compose.dev.yaml](../infra/compose.dev.yaml) already includes the shared services file.
- [ ] Add primary and admin container names to `allowed_container_names` and `service_name_for_container` in [backend/app/infra_docker.py](../backend/app/infra_docker.py).
- [ ] Inspect the pinned image user, `id`, declared volumes and entrypoint ownership behavior. Add every persistent path (including image-declared config/log volumes) to the `data-init` folder/UID/GID/mode table (0700 or 0750), its fixed reset allow-list, and the README table. Make the service depend on `data-init` with `condition: service_completed_successfully`.
- [ ] Add the image to the major-version `ignore` list in [.github/dependabot.yml](../.github/dependabot.yml).
- [ ] Update the service/admin sets, port and bind-mount counts, expected folder paths and required-secret checks in [backend/tests/test_compose_policy.py](../backend/tests/test_compose_policy.py).
- [ ] If a new Docker API operation is required, allow only that operation in both [infra/compose.prod.yaml](../infra/compose.prod.yaml) and [infra/docker-socket-proxy.haproxy.cfg](../infra/docker-socket-proxy.haproxy.cfg), and test it in [test_compose_policy.py](../backend/tests/test_compose_policy.py); normal service registration needs no new proxy operation.

## Backend

- [ ] Create a sibling of [backend/app/services/qdrant/](../backend/app/services/qdrant/) named after the service key, with the same three-file package structure described below.
- [ ] Add a package export like [qdrant/__init__.py](../backend/app/services/qdrant/__init__.py), replacing the class name for the new service.

```python
from .adapter import QdrantService

__all__ = ["QdrantService"]
```

- [ ] Add an adapter like [qdrant/adapter.py](../backend/app/services/qdrant/adapter.py), subclass [BaseService](../backend/app/services/base.py), implement `connection_url`, `get_info` and `overview_metric`, and close any pooled client in `close`.
- [ ] Bound upstream calls and result sizes, keep blocking work off the event loop, and map driver failures to safe domain errors from [backend/app/errors.py](../backend/app/errors.py).
- [ ] Add request, result and info models like [qdrant/schemas.py](../backend/app/services/qdrant/schemas.py), including a unique literal `name` for the info wrapper; reuse shared models from [backend/app/schemas.py](../backend/app/schemas.py).
- [ ] Add resource-name validators to [backend/app/validators.py](../backend/app/validators.py) and use them in both request models and path parameters.
- [ ] Export the adapter from [backend/app/services/__init__.py](../backend/app/services/__init__.py), create one instance in [registry.py](../backend/app/services/registry.py), and add it to `SERVICES`.
- [ ] Add the fallback metric label to `METRIC_LABELS` in [backend/app/services/overview.py](../backend/app/services/overview.py); overview collection and shutdown already iterate the registry.
- [ ] Import the new info wrapper and add it to `ServiceInfoResponse` in [backend/app/services/responses.py](../backend/app/services/responses.py), keeping the `name` discriminator and every existing member.

Existing union entry, shown as an excerpt:

```python
    | QdrantInfoResponse
```

- [ ] Add typed query and resource routes to [backend/app/routers/services.py](../backend/app/routers/services.py); reuse authenticated generic status/info/log/action routes, return 201 for creates and 204 for empty success.
- [ ] Add the driver dependency to [backend/pyproject.toml](../backend/pyproject.toml) with uv and commit the updated [backend/uv.lock](../backend/uv.lock).

```bash
cd backend
uv add <driver-package>
```

- [ ] Add unit and `integration`-marked tests in a sibling of [backend/tests/services/qdrant/](../backend/tests/services/qdrant/); follow [test_qdrant_adapter.py](../backend/tests/services/qdrant/test_qdrant_adapter.py) and [test_qdrant_integration.py](../backend/tests/services/qdrant/test_qdrant_integration.py), prefix live resources with `ih_test_` and remove them in `finally`.
- [ ] Add route, validation, response-schema and error cases to [backend/tests/test_services_api.py](../backend/tests/test_services_api.py), and include the service in [test_service_overview_integration.py](../backend/tests/test_service_overview_integration.py).
- [ ] Review shared container/action/metadata expectations in [test_container_actions.py](../backend/tests/test_container_actions.py) and [test_service_metadata.py](../backend/tests/test_service_metadata.py), and add coverage for new behavior.
- [ ] Include new secrets in the log-redaction checks in [backend/tests/test_logging_health.py](../backend/tests/test_logging_health.py); review scanner findings against [.secrets.baseline](../.secrets.baseline) without suppressing real secrets.

## Frontend

- [ ] Create a sibling of [frontend/src/services/qdrant/](../frontend/src/services/qdrant/) with [Overview.tsx](../frontend/src/services/qdrant/Overview.tsx), [Query.tsx](../frontend/src/services/qdrant/Query.tsx) and [index.tsx](../frontend/src/services/qdrant/index.tsx) as the model; keep service-specific helpers and their tests in that folder.
- [ ] Compose the page with [frontend/src/components/service-page/ServicePage.tsx](../frontend/src/components/service-page/ServicePage.tsx) and the existing shared dialogs, resource table, connect panel and query controls.
- [ ] Add the lazy page import and protected route in [frontend/src/App.tsx](../frontend/src/App.tsx).
- [ ] Add any admin-console label in [frontend/src/lib/services-meta.ts](../frontend/src/lib/services-meta.ts) and the page title in [route-titles.ts](../frontend/src/lib/route-titles.ts).
- [ ] Add query/request aliases and API functions in [frontend/src/lib/api.ts](../frontend/src/lib/api.ts), deriving types from the generated schema rather than writing response shapes by hand.
- [ ] Add connection snippets and credential variable names to [frontend/src/lib/connect.ts](../frontend/src/lib/connect.ts), with coverage in [connect.test.ts](../frontend/src/lib/connect.test.ts).
- [ ] Add resource mutation hooks to [frontend/src/hooks/useResources.ts](../frontend/src/hooks/useResources.ts) when needed; [hooks/index.ts](../frontend/src/hooks/index.ts) already re-exports that module.
- [ ] Review [NavRail.tsx](../frontend/src/components/layout/NavRail.tsx) and [CommandPaletteHost.tsx](../frontend/src/components/CommandPaletteHost.tsx): both use the overview response, so they need no static service entry; update the nav loading-placeholder count for eight services.
- [ ] Update the rack loading-placeholder count in [ServiceRack.tsx](../frontend/src/components/rack/ServiceRack.tsx) and review seven-service summary fixtures in [service-state.test.ts](../frontend/src/lib/service-state.test.ts).
- [ ] Regenerate [frontend/src/lib/api-schema.d.ts](../frontend/src/lib/api-schema.d.ts) from the repository root after changing backend schemas or routes; never edit it by hand.

```bash
make api-types
```

## Scripts and tooling

- [ ] Add the service to `CORE_SERVICES`, any admin UI to `ADMIN_SERVICES`, and update service-count help text in [Makefile](../Makefile).
- [ ] Add relevant URLs to [scripts/devctl.py](../scripts/devctl.py) and assertions to [backend/tests/test_devctl.py](../backend/tests/test_devctl.py).
- [ ] Review [.github/workflows/ci.yml](../.github/workflows/ci.yml) for service-specific host prerequisites; its existing Make targets already start the core services and run integration tests.

## Documentation

- [ ] Update the service list, ports/admin-UI table and configuration groups in [README.md](../README.md), plus the service list in [AGENTS.md](../AGENTS.md).
- [ ] Update [backend/README.md](../backend/README.md) or [frontend/README.md](../frontend/README.md) if the package structure changes; update [docs/UPGRADING.md](UPGRADING.md) only when existing installations need migration steps.

## Finish

Run from the repository root with dev selected; dev and production share DATA_DIR and must not run together. The live tests require the dev stack.

```bash
make check
make up bootstrap
make test-integration
```

Run all pre-commit hooks before review:

```bash
pre-commit run --all-files
```

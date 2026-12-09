# Infra Hub frontend

React 19, Vite, Tailwind v4 and shadcn/ui dashboard. Node 26 and pnpm 12.26.0 (setup is in the [root README](../README.md)). It reads the root `.env` (`WEB_HOST`, `WEB_PORT`, `API_HOST`, `API_PORT`) and calls the backend through the relative `/api/v2` path: Vite proxies it in development, nginx in production.

## Layout

| Path                                                         | Contents                                                                        |
| ------------------------------------------------------------ | ------------------------------------------------------------------------------- |
| `src/pages/`                                                 | Dashboard, containers, settings, login                                          |
| `src/components/`                                            | Shared components; `ui/` holds shadcn primitives                                |
| [src/components/rack/](src/components/rack/)                 | Dashboard service rack                                                          |
| [src/components/service-page/](src/components/service-page/) | Shared service-page components                                                  |
| [src/services/](src/services/)                               | One folder per service with Overview, Query, index and service-specific helpers |
| `src/hooks/`, `src/context/`                                 | TanStack Query hooks, auth context                                              |
| `src/lib/`                                                   | API client, helpers, `api-schema.d.ts` (generated)                              |
| `src/index.css`                                              | Design tokens (rack-panel theme, IBM Plex fonts)                                |

`src/lib/api-schema.d.ts` is generated from the backend OpenAPI schema. Never edit it; run `make api-types` from the repo root after changing backend schemas.

## Checks

Run from this directory (or use `make check` at the repo root):

```bash
pnpm format:check
pnpm lint
pnpm typecheck
pnpm test
pnpm build
pnpm dev    # Vite dev server (needs the backend; `make dev` starts both)
```

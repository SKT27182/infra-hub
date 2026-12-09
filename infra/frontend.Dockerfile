# Frontend image (build context: frontend/). Caddy serves the built SPA and
# proxies /api/ to the backend (see infra/Caddyfile, copied from the repo root
# via the compose build `additional_contexts`).

FROM node:26.14.0-slim@sha256:0266f6c9d930c7e62881a56f737231ea23fc02b0e96703da0784a09032f71389 AS build
# Node 25+ ships without corepack: install the exact pnpm pinned in package.json.
RUN npm install --global pnpm@12.26.0
WORKDIR /app
COPY package.json pnpm-lock.yaml pnpm-workspace.yaml ./
RUN --mount=type=cache,target=/root/.local/share/pnpm/store \
    pnpm install --frozen-lockfile
COPY . .
RUN pnpm build

FROM caddy:2.11.9-alpine@sha256:003a97808e781aa9f7e75cc2f43d34d461099031faf5e20faefb9f61126836f0 AS runtime
# Port 8080 needs no file capability; remove it for non-root + no-new-privileges.
RUN setcap -r /usr/bin/caddy \
    && addgroup -g 10001 app \
    && adduser -D -H -u 10001 -G app app
ENV XDG_DATA_HOME=/tmp/caddy/data XDG_CONFIG_HOME=/tmp/caddy/config
COPY --from=infra Caddyfile /etc/caddy/Caddyfile
COPY --from=build /app/dist /srv
USER 10001:10001
EXPOSE 8080

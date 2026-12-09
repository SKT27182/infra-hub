# Frontend image (build context: frontend/). nginx serves the built SPA and
# proxies /api/ to the backend (see infra/nginx.conf, copied from the repo root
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

FROM nginxinc/nginx-unprivileged:1.31.7-alpine3.24@sha256:b5047b9b76845eac124358373c6852377c52e4b05834a47647e955dd91cb8f1e AS runtime
COPY --from=infra nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=infra nginx-security-headers.conf /etc/nginx/security-headers.conf
COPY --from=build /app/dist /usr/share/nginx/html
EXPOSE 8080

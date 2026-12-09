# Backend image (build context: backend/). Used by the `bootstrap` and `api`
# services of compose.prod.yaml.

FROM ghcr.io/astral-sh/uv:0.13.13@sha256:b22461f453ec935bce4a4c3f81f6a0b108868936a28d19ba268187a561bb27af AS uv

FROM python:3.14.10-slim-trixie@sha256:f57c4c23b985d95deea5bc5249e2f9c8a512b4cc9d5d3fd31900cbd2f5f0a604 AS build
COPY --from=uv /uv /usr/local/bin/uv
# Build the venv at its final path: console-script shebangs are absolute.
ENV UV_COMPILE_BYTECODE=0 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never UV_PROJECT_ENVIRONMENT=/opt/venv
WORKDIR /build
COPY pyproject.toml uv.lock README.md ./
COPY app ./app
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-dev --no-editable

FROM python:3.14.10-slim-trixie@sha256:f57c4c23b985d95deea5bc5249e2f9c8a512b4cc9d5d3fd31900cbd2f5f0a604 AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/opt/venv/bin:$PATH"
RUN groupadd --system --gid 10001 infrahub \
    && useradd --system --uid 10001 --gid 10001 --no-create-home --shell /usr/sbin/nologin infrahub
# The project is installed into the venv (no editable install), so the venv is
# the only thing copied besides the Alembic files used by `python -m app.cli`.
COPY --from=build /opt/venv /opt/venv
WORKDIR /srv/backend
COPY alembic.ini ./
COPY alembic ./alembic
USER 10001:10001
EXPOSE 8888
# Logs are JSON lines on stdout. No access log from uvicorn (the app has its own).
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8888", "--no-access-log"]

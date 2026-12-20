FROM python:3.15.2-slim-bookworm AS base

COPY --from=ghcr.io/astral-sh/uv:0.13.13 /uv /uvx /bin/

ENV PATH="/opt/venv/bin:$PATH" \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    PYTHONPATH=/app/src \
    HOME=/tmp/home \
    RUFF_CACHE_DIR=/tmp/ruff-cache \
    MYPY_CACHE_DIR=/tmp/mypy-cache \
    COVERAGE_FILE=/tmp/.coverage

WORKDIR /app

RUN mkdir -p /tmp/home /tmp/uv-cache /tmp/ruff-cache /tmp/mypy-cache && chmod 1777 /tmp/home /tmp/uv-cache /tmp/ruff-cache /tmp/mypy-cache

COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

COPY src ./src
COPY alembic.ini ./alembic.ini
COPY migrations ./migrations
RUN uv sync --frozen --no-dev

FROM base AS dev
ENV PYTHONPATH=/app/src:/app
RUN uv sync --frozen --all-groups
COPY load/__init__.py load/bots.py load/game.py load/reset_field.py ./load/
COPY tests ./tests
RUN chmod -R a+rX /app
WORKDIR /workspace

CMD ["uvicorn", "kotiki.main:app", "--host", "0.0.0.0", "--port", "8000"]

FROM base AS prod
RUN useradd --system --uid 10001 --create-home --home-dir /home/kotiki kotiki
ENV HOME=/home/kotiki
USER kotiki

CMD ["uvicorn", "kotiki.main:app", "--host", "0.0.0.0", "--port", "8000"]

# The API and the worker share one image.
#   docker build -t travelmind .
#   API:    the default command
#   worker: docker run ... travelmind python scripts/worker.py
#   schema: docker run ... travelmind alembic upgrade head
FROM ghcr.io/astral-sh/uv:0.14.0 AS uv

FROM python:3.13-slim
COPY --from=uv /uv /usr/local/bin/uv
WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy PYTHONUNBUFFERED=1 PATH="/app/.venv/bin:$PATH"

# Dependencies first, so that changing the code does not download them again.
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --locked --no-dev --no-install-project

COPY src ./src
COPY scripts ./scripts
COPY migrations ./migrations
COPY alembic.ini ./
RUN uv sync --locked --no-dev && rm /usr/local/bin/uv \
    && useradd --system --uid 10001 app && mkdir .cache && chown app .cache

# Not root: a fault in the app must not give control of the container.
USER app
EXPOSE 8000
CMD ["uvicorn", "travelmind.api.app:app", "--host", "0.0.0.0", "--port", "8000"]

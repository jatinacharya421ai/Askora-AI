# One image for gateway, auth, chat, billing and the migration job.
FROM python:3.12-slim AS build
COPY --from=ghcr.io/astral-sh/uv:0.14.0 /uv /bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR /srv
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
COPY askora ./askora
RUN uv sync --frozen --no-dev --no-editable

FROM python:3.12-slim
RUN useradd --uid 10001 --no-create-home askora
WORKDIR /srv
COPY --from=build /srv/.venv ./.venv
COPY alembic.ini ./
COPY migrations ./migrations
ENV PATH="/srv/.venv/bin:$PATH" PYTHONUNBUFFERED=1 HOST=0.0.0.0
USER askora
ENTRYPOINT ["python", "-m", "askora"]
CMD ["gateway"]

FROM python:3.12-slim AS build
COPY --from=ghcr.io/astral-sh/uv:0.14.0 /uv /bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR /srv
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
COPY app ./app
RUN uv sync --frozen --no-dev --no-editable

FROM python:3.12-slim
# DejaVu has the rupee sign and other characters the built-in PDF fonts lack.
RUN apt-get update && apt-get install -y --no-install-recommends fonts-dejavu-core && rm -rf /var/lib/apt/lists/* \
  && useradd --uid 10001 --no-create-home askora && install -d -o askora /data/files
WORKDIR /srv
COPY --from=build /srv/.venv ./.venv
ENV PATH="/srv/.venv/bin:$PATH" PYTHONUNBUFFERED=1 HOME=/tmp
USER askora
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8084} --no-access-log --no-server-header --timeout-keep-alive 120 --timeout-graceful-shutdown 20"]

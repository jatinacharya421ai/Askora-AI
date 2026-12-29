# Development

Install Docker Desktop, Node 24 and [uv](https://docs.astral.sh/uv/). Create `.env` first (see the README).

## Run the services outside Docker

Start the stores, then each service in its own terminal:

```powershell
docker compose -f compose.yaml -f compose.dev.yaml up --detach postgres redis qdrant migrate
```

| Folder | Command |
|---|---|
| `platform_api` | `uv run python -m askora auth --reload` (also `chat`, `billing`, `gateway`) |
| `agent` | `uv run uvicorn app.main:app --port 8084 --reload` |
| `frontend` | `npm ci`, then `npm run dev`, and open http://localhost:5173 |

Without `RAZORPAY_KEY_ID` and `RAZORPAY_KEY_SECRET`, billing runs with buying switched off.

## Checks

| Folder | Commands |
|---|---|
| `platform_api` | `uv run ruff check .` and `uv run pytest -n auto` |
| `agent` | `uv run ruff check .` and `uv run pytest -n auto` |
| `frontend` | `npm run lint`, `npm test`, `npm run build` |
| root, with the demo running | `uv run --with httpx --with pytest pytest tests/e2e` |

Platform database tests need a disposable database and are skipped without one:

```powershell
docker run --rm -d --name askora-test-pg -e POSTGRES_PASSWORD=test -e POSTGRES_DB=askora_test -p 127.0.0.1:55432:5432 postgres:17-alpine
```

```powershell
$env:TEST_DATABASE_URL = "postgresql+psycopg://postgres:test@127.0.0.1:55432/askora_test"
```

## Changing the database

Edit the models, then in `platform_api` run `uv run alembic revision --autogenerate -m "what changed"`. Review the file.
A test fails if migrations and models disagree. Add columns before using them and remove them one release later.

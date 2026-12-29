<div align="center">

<img src="frontend/public/mark.svg" width="72" alt="Askora AI logo">

# Askora AI

**One chat, eight AI specialists.** Ask a question, attach a file or describe what you want made,
and the right specialist picks it up.

[![CI](https://github.com/jatinacharya421ai/Askora-AI/actions/workflows/ci.yml/badge.svg)](https://github.com/jatinacharya421ai/Askora-AI/actions/workflows/ci.yml)
![Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![React 19](https://img.shields.io/badge/React-19-20232A?logo=react&logoColor=61DAFB)
![PostgreSQL 17](https://img.shields.io/badge/PostgreSQL-17-4169E1?logo=postgresql&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-Compose-2496ED?logo=docker&logoColor=white)

</div>

![Askora AI building a pomodoro timer and running it in the live preview](docs/images/code.png)

<table>
  <tr>
    <td width="50%"><img src="docs/images/search.jpg" alt="A web search answer with images and numbered sources"></td>
    <td width="50%"><img src="docs/images/slides.png" alt="A generated slide deck, ready to download"></td>
  </tr>
  <tr>
    <td align="center">Web answers with numbered sources</td>
    <td align="center">Slide decks ready to download</td>
  </tr>
</table>

## What it does

| Specialist | What you get |
|---|---|
| Chat | Answers that remember the conversation |
| Search | Live web results with linked sources and images |
| Code | Small web projects with a code viewer and live preview |
| PDF | Formatted reports to download |
| Slides | PowerPoint decks to download |
| Image | Pictures from a description |
| Vision | Explanations of pictures you attach |
| Documents | Answers from your own PDFs, with page numbers |

There is also Google sign-in, saved chats, and a credit system with Razorpay checkout.

## How it works

```mermaid
flowchart LR
    Browser["React app"] --> Caddy --> Gateway
    Gateway --> Auth["Auth and credits"]
    Gateway --> Chat["Chat history"]
    Gateway --> Billing
    Gateway --> Agent["AI agent<br/>LangGraph router and 8 specialists"]
    Auth --> PG[("PostgreSQL")]
    Chat --> PG
    Billing --> PG
    Billing --> Razorpay
    Gateway --> Redis[("Redis")]
    Agent --> Redis
    Agent --> Qdrant[("Qdrant<br/>PDF search")]
    Agent --> Providers["Gemini and Tavily"]
```

The gateway is the only public service. Answers stream to the browser as they are written.

## Engineering highlights

- **Credits stay correct.** A charge is a single conditional database update, so a balance cannot go below zero even
  when requests arrive together. Failed answers are refunded.
- **Save first, charge second.** Nobody pays for an answer that was lost, and a stopped answer keeps the text so far.
- **Payments are checked with the provider.** Credits are added once per order, and only after Razorpay reports the
  money as captured.
- **Each service sees only its own data.** Auth, chat and billing use separate database logins and schemas.
- **Busy AI providers are expected.** A second model is tried, then the person gets a clear message and is not charged.
- **Tested at every level.** Over 230 automated tests cover the services, the agent, the interface and the whole
  running app.

## Built with

| Area | Tools |
|---|---|
| Frontend | React 19, Vite, Tailwind CSS 4, Redux Toolkit, Monaco Editor |
| Backend | Python 3.12, FastAPI, SQLAlchemy 2, Alembic |
| AI | LangGraph, LangChain, Google Gemini, Tavily, Qdrant |
| Data | PostgreSQL 17, Redis 7 |
| Running it | Docker Compose, Caddy, GitHub Actions, Terraform for Google Cloud Run |

## Try it without any keys

You need Docker Desktop running.

```powershell
docker compose --env-file tests/e2e/demo.env -f compose.yaml -f compose.demo.yaml up --build --detach --wait
```

Open http://127.0.0.1:8000 (not `localhost`, which would share its login with the real app) and choose **Continue with Google**. Sign-in, AI replies, web results and
payments are samples. Credits, chats, files, PDF search and streaming are real. To stop it:

```powershell
docker compose --env-file tests/e2e/demo.env -f compose.yaml -f compose.demo.yaml down
```

## Run it for real

1. Create your settings file. This also makes random private passwords.

   ```powershell
   node scripts/make-env.mjs
   ```

2. Open `.env` and fill in:

   | Setting | Where to find it | Needed for |
   |---|---|---|
   | `FIREBASE_PROJECT_ID`, `VITE_FIREBASE_*` | Firebase console, Project settings, Your apps | Signing in |
   | `GOOGLE_API_KEY` | Google AI Studio, API keys | All AI answers |
   | `GROQ_API_KEY` | Groq console | Optional, only for `groq:` models |
   | `TAVILY_API_KEY` | Tavily dashboard | Optional, web search |
   | `RAZORPAY_*` | Razorpay dashboard, test mode | Optional, buying credits |

3. Start it, then open http://localhost.

   ```powershell
   docker compose up --build --detach --wait
   ```

After changing `.env`, run the same command again. `docker compose down` stops the app and keeps your data.
Adding `--volumes` deletes the data.

## What is where

| Folder | Contents |
|---|---|
| `frontend/` | React app |
| `platform_api/` | Gateway, auth, chat and billing services, and database migrations |
| `agent/` | AI routing, the eight specialists, files and document search |
| `deploy/`, `infra/` | Web server settings, cloud scripts and Terraform |
| `tests/e2e/` | Demo stand-ins and tests of the whole app |
| `docs/` | [How it works](docs/architecture.md), [development](docs/development.md), [operations](docs/operations.md) |

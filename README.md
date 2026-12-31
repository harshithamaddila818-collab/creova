# Creova — Multi-Agent Social Media Automation Platform

**Creova** is an AI multi-agent platform for drafting, reviewing, scheduling, and cross-posting content across **LinkedIn** and **Instagram** via **Telegram** and **Publora**. It combines automated trend scouting, post generation, a 4-pass humanizer, a Next.js web dashboard, and safe local testing with `DRY_RUN` mode.

## Key Features
- **Multi-Platform Publishing:** Schedules and publishes text, image, and video/Reel posts to **LinkedIn** and **Instagram** through Publora.
- **Multi-Agent Pipeline:** Scouts ArXiv & AI research, drafts posts using structured hook formulas, humanizes copy across 4 passes, and stores feedback memory for continuous improvement.
- **Interactive Telegram Bot:** Draft, review, approve, schedule, or regenerate posts directly from Telegram.
- **Web Dashboard (`frontend/`):** Next.js interface for managing connected accounts, approval inbox, content calendar, agent monitoring, and analytics logs.
- **Safe Demo Mode (`DRY_RUN`):** Set `DRY_RUN=true` in `.env` to simulate publishing locally without consuming live API quota.
- **Resilient Error Handling:** Separates permanent API errors (`action_required`, e.g. post limits or expired connections) from retryable network/server failures.

## Project Structure
```text
creova/
├── agents/             # Trend scout, post architect, humanizer, image & networking agents
├── core/               # Config, SQLite database, feedback memory, knowledge vault
├── creova/             # Multi-agent API routes, campaign planner, connectors, scheduler
├── frontend/           # Next.js web dashboard
├── lib/                # Publora client, Telegram bot, LLM/ArXiv/image/GIF clients
├── tests/              # Unit & platform tests (test_creova.py, test_idempotency.py)
├── main.py             # Telegram bot listener & 24/7 background scheduler
├── orchestrator.py     # Agent pipeline & publishing orchestration
├── creova_server.py    # FastAPI server entrypoint
├── render.yaml         # Render deployment manifest
└── Dockerfile          # Container configuration

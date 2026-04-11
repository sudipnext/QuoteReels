# QuoteReels backend

Layout:

- **`app/api/`** — FastAPI routers (`v1/endpoints/`), dependencies, `schemas.py`.
- **`app/core/`** — `config.py` (env keys), `settings.py`, `logging.py`.
- **`app/domain/`** — Studio/script/video models.
- **`app/services/`** — `studio/`, `script/`, `audio/`, `video/`.
- **`app/infrastructure/`** — `llm/`, `tts/`, `stock/`, `storage/`, `ffmpeg/`.
- **`app/utils/`** — Small helpers.

Run (creates **`backend/.venv`** locally; do not commit it):

```bash
cd backend
uv sync
uv run uvicorn asgi:app --reload --host 0.0.0.0 --port 8000
```

Place **`.env`** in the **repository root** (parent of `backend/`). For Docker, use **`docker compose`** from the repo root (see root `README.md`).

# Build from repository root: docker compose build
FROM ghcr.io/astral-sh/uv:python3.12-bookworm

RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*

# Keeps REPO_ROOT = /repo (parents[3] from app/core/settings.py)
WORKDIR /repo/backend

COPY backend/pyproject.toml backend/uv.lock ./
# studio-tts pulls KittenTTS + torch (large); image is bigger but generation prefers local speech.
RUN uv sync --frozen --group studio-tts

COPY backend/ .

ENV PATH="/repo/backend/.venv/bin:$PATH"
# Prefer CPU inference for KittenTTS / torch when a GPU is visible on the host.
ENV CUDA_VISIBLE_DEVICES=""
EXPOSE 8000

CMD ["uv", "run", "uvicorn", "asgi:app", "--host", "0.0.0.0", "--port", "8000"]

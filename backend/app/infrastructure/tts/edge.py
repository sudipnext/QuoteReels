"""Microsoft Edge TTS (list voices, file output)."""

from __future__ import annotations

import asyncio
import logging
import random
import socket
import time
from pathlib import Path

import edge_tts
from aiohttp import client_exceptions

logger = logging.getLogger(__name__)

_EDGE_SAVE_ATTEMPTS = 5
_EDGE_SAVE_BASE_DELAY_SEC = 0.9


def _edge_save_transient(exc: BaseException) -> bool:
    """True when a short retry may help (Docker/VPN DNS flakiness, etc.)."""
    if isinstance(exc, client_exceptions.ClientConnectorDNSError):
        return True
    if isinstance(exc, client_exceptions.ClientConnectorError):
        return True
    if isinstance(exc, (client_exceptions.ServerDisconnectedError, TimeoutError, asyncio.TimeoutError)):
        return True
    if isinstance(exc, OSError):
        # e.g. socket.gaierror: [Errno -3] Temporary failure in name resolution
        errno = getattr(exc, "errno", None)
        if errno == socket.EAI_AGAIN or errno == -3:
            return True
    msg = str(exc).lower()
    return "name resolution" in msg or "temporary failure" in msg or "connection reset" in msg


class TTSClient:
    """Edge TTS helper (list voices, write audio file)."""

    def list_voices(self, lang: str | None = None):
        async def get_voices():
            voices = await edge_tts.voices.list_voices()
            if lang:
                voices = [v for v in voices if v["Locale"].startswith(lang)]
            return voices

        return asyncio.run(get_voices())

    def generate_voice(self, text: str, voice: str, output_file: str) -> None:
        async def synthesize():
            communicate = edge_tts.Communicate(text, voice)
            await communicate.save(output_file)

        asyncio.run(synthesize())


async def edge_tts_save(text: str, voice: str, output_path: str) -> None:
    t0 = time.perf_counter()
    logger.info(
        "Edge TTS: synthesize voice=%s chars=%d -> %s",
        voice,
        len(text or ""),
        output_path,
    )
    out = Path(output_path)
    for attempt in range(1, _EDGE_SAVE_ATTEMPTS + 1):
        try:
            comm = edge_tts.Communicate(text, voice)
            await comm.save(output_path)
            logger.info(
                "Edge TTS: saved in %.2fs (attempt %d/%d)",
                time.perf_counter() - t0,
                attempt,
                _EDGE_SAVE_ATTEMPTS,
            )
            return
        except Exception as e:
            if attempt >= _EDGE_SAVE_ATTEMPTS or not _edge_save_transient(e):
                raise
            delay = _EDGE_SAVE_BASE_DELAY_SEC * (2 ** (attempt - 1)) + random.uniform(0, 0.35)
            delay = min(delay, 12.0)
            logger.warning(
                "Edge TTS: attempt %d/%d failed (%s); retrying in %.1fs",
                attempt,
                _EDGE_SAVE_ATTEMPTS,
                e,
                delay,
            )
            try:
                if out.exists():
                    out.unlink()
            except OSError:
                pass
            await asyncio.sleep(delay)
    raise RuntimeError("Edge TTS: retry loop exited unexpectedly")

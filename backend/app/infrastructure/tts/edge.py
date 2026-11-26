"""Microsoft Edge neural speech and word boundaries."""

from __future__ import annotations

import asyncio
from pathlib import Path

import edge_tts
from aiohttp import ClientConnectionError


class TTSClient:
    def list_voices(self, lang: str | None = None):
        async def get_voices():
            voices = await edge_tts.voices.list_voices()
            return [v for v in voices if not lang or v["Locale"].startswith(lang)]

        return asyncio.run(get_voices())

    def generate_voice(self, text: str, voice: str, output_file: str) -> None:
        asyncio.run(edge_tts_save(text, voice, output_file))


async def edge_tts_save(
    text: str, voice: str, output_path: str, rate: str = "+0%",
) -> list[tuple[float, float, str]]:
    out = Path(output_path)
    for attempt in range(2):
        try:
            words = []
            stream = edge_tts.Communicate(
                text, voice, rate=rate, boundary="WordBoundary",
                connect_timeout=5, receive_timeout=8,
            )
            with out.open("wb") as file:
                async for chunk in stream.stream():
                    if chunk["type"] == "audio":
                        file.write(chunk["data"])
                    elif chunk["type"] == "WordBoundary":
                        start = chunk["offset"] / 10_000_000
                        end = start + chunk["duration"] / 10_000_000
                        words.append((start, end, chunk["text"]))
            return words
        except (ClientConnectionError, TimeoutError):
            out.unlink(missing_ok=True)
            if attempt:
                raise
            await asyncio.sleep(0.4)
        except Exception:
            out.unlink(missing_ok=True)
            raise
    raise RuntimeError("Speech service unavailable")

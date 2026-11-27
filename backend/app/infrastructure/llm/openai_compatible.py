"""Text generation through the OpenAI-compatible Chat Completions API."""

from __future__ import annotations

import logging
from typing import Literal

import requests

from app.core.config import Config

logger = logging.getLogger(__name__)


class TextModelError(RuntimeError):
    """The configured text model could not complete the request."""


class TextModelClient:
    def __init__(self):
        self._api_key = Config.text_model_key()
        self._openrouter = Config.MODEL_PROVIDER == "openrouter"
        self._base_url = "https://openrouter.ai/api/v1" if self._openrouter else Config.OPENAI_BASE_URL
        self._model = Config.OPENROUTER_MODEL if self._openrouter else Config.OPENAI_MODEL
        if not self._api_key or not self._model:
            raise TextModelError("The text model needs an API key and model ID.")

    def analyze_content(
        self, prompt: str, *, json_mode: bool = False, max_tokens: int = 1800, response_timeout: int = 18,
    ) -> str:
        payload = {
            "model": self._model,
            "messages": [{"role": "user", "content": prompt}],
            "max_tokens": max_tokens,
            "temperature": 0.55,
        }
        if json_mode:
            payload["response_format"] = {"type": "json_object"}
        if self._openrouter:
            payload["reasoning"] = {"enabled": False}
        try:
            response = requests.post(
                f"{self._base_url.rstrip('/')}/chat/completions",
                headers={"Authorization": f"Bearer {self._api_key}"},
                json=payload, timeout=(5, response_timeout),
            )
            response.raise_for_status()
            text = (response.json()["choices"][0]["message"].get("content") or "").strip()
        except (requests.RequestException, ValueError, IndexError, KeyError, TypeError) as exc:
            status = getattr(getattr(exc, "response", None), "status_code", None)
            logger.warning("Text model request failed: status=%s error=%s", status, type(exc).__name__)
            raise TextModelError("The text model request failed.") from None
        if not text:
            raise TextModelError("The text model returned an empty response.")
        return text

    def analyze_quote_category(self, quote: str, categories: list) -> str:
        return self.analyze_content(
            f"Choose which category best fits this quote: {quote}\n"
            f"Categories: {categories}\nReturn only the category name."
        )

    def give_nice_searchable_parameter_for_given_text(
        self, text: str, provider: Literal["pixels", "pixabay"] = "pixabay",
    ) -> str:
        if provider not in ("pixels", "pixabay"):
            raise ValueError("Provider must be either 'pixels' or 'pixabay'")
        site = "Pexels" if provider == "pixels" else "Pixabay"
        return self.analyze_content(
            f"Suggest a short English stock video search query for {site} based on this text: {text}\n"
            "Return only the search query."
        )

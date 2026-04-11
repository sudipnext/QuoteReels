import logging
from typing import Any, Literal, Optional

import google.generativeai as genai
from groq import Groq

from app.core.config import Config

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


class GeminiAPIError(Exception):
    """Raised when the configured text LLM (Gemini or Groq) fails."""

    def __init__(self, message: str, original_error: Optional[Exception] = None):
        super().__init__(message)
        self.original_error = original_error


class GeminiAPI:
    """Text generation for quotes and video search hints via Gemini or Groq (`MODEL_PROVIDER`)."""

    def __init__(self):
        self._provider = Config.MODEL_PROVIDER if Config.MODEL_PROVIDER == "groq" else "gemini"
        self._groq_client: Optional[Groq] = None
        self._groq_model: str = ""
        self.model: Any = None

        if self._provider == "groq":
            if not Config.GROQ_API_KEY:
                raise GeminiAPIError("GROQ_API_KEY environment variable not set")
            try:
                self._groq_client = Groq(api_key=Config.GROQ_API_KEY)
                self._groq_model = (Config.GROQ_MODEL or "llama-3.1-8b-instant").strip()
            except Exception as e:
                raise GeminiAPIError("Failed to initialize Groq client", original_error=e)
            return

        if not Config.GEMINI_API_KEY:
            raise GeminiAPIError("GEMINI_API_KEY environment variable not set")
        try:
            genai.configure(api_key=Config.GEMINI_API_KEY)
            model_name = (Config.GEMINI_MODEL or "gemini-2.0-flash").strip().removeprefix("models/")
            self.model = genai.GenerativeModel(model_name)
        except Exception as e:
            raise GeminiAPIError("Failed to initialize Gemini API", original_error=e)

    def _analyze_groq(self, prompt: str) -> str:
        assert self._groq_client is not None
        completion = self._groq_client.chat.completions.create(
            model=self._groq_model,
            messages=[{"role": "user", "content": prompt}],
            temperature=0.4,
            max_tokens=2048,
            top_p=1,
            stream=False,
        )
        choice = completion.choices[0].message
        text = (choice.content or "").strip()
        if not text:
            raise GeminiAPIError("Empty response from Groq API")
        return text

    def _analyze_gemini(self, prompt: str) -> str:
        response = self.model.generate_content(prompt)
        if not response or not response.text:
            raise GeminiAPIError("Empty response from Gemini API")
        return response.text.strip()

    def analyze_content(self, prompt: str) -> str:
        label = "Groq" if self._provider == "groq" else "Gemini"
        plen = len(prompt or "")
        logger.info("LLM %s: generate start prompt_chars=%d", label, plen)
        try:
            if self._provider == "groq":
                out = self._analyze_groq(prompt)
            else:
                out = self._analyze_gemini(prompt)
            logger.info(
                "LLM %s: generate ok response_chars=%d",
                label,
                len(out or ""),
            )
            return out
        except GeminiAPIError:
            raise
        except Exception as e:
            logger.error("%s API error: %s", label, str(e))
            raise GeminiAPIError(
                f"Failed to analyze content with {label} API",
                original_error=e,
            )

    def analyze_quote_category(self, quote: str, categories: list) -> str:
        prompt = f"""
        Analyze this quote and match it with the most appropriate category.

        Quote: "{quote}"

        Available categories:
        {categories}

        Return only the category name that best matches the quote's theme and emotion.
        Do not include any additional text or explanation.
        """

        return self.analyze_content(prompt)

    def give_nice_searchable_parameter_for_given_text(
        self, text: str, provider: Literal["pixels", "pixabay"] = "pixabay"
    ) -> str:
        if provider not in ["pixels", "pixabay"]:
            raise ValueError("Provider must be either 'pixels' or 'pixabay'")
        if provider == "pixabay":
            prompt = f"""
            Generate a nice searchable parameter for the following text. It should be concise and relevant and it will be used to search for videos on pixabay or pexels api so be careful about the words you use.

            Text: "{text}"

            Return only the generated parameter without any additional text or explanation.
            """
        else:
            prompt = f"""
            Generate a nice searchable parameter for the following text. It should be concise and relevant and it will be used to search for videos on pixels api so be careful about the words you use.

            Text: "{text}"

            Return only the generated parameter without any additional text or explanation.
            """

        return self.analyze_content(prompt)

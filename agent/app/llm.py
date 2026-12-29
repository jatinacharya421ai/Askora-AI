"""Model clients selected by "provider:model"."""

from functools import lru_cache

from langchain_core.language_models import BaseChatModel
from langchain_core.runnables import Runnable
from pydantic import BaseModel

from .config import Settings
from .errors import not_configured

DEFAULT_MAX_TOKENS = 4096
RETRIES = 2


class Models:
    def __init__(self, settings: Settings):
        self._settings = settings
        self._cached = lru_cache(maxsize=32)(self._with_fallback)

    def chat(self, spec: str, temperature: float, max_tokens: int = DEFAULT_MAX_TOKENS) -> Runnable:
        """A streaming model that switches to another if it fails before answering."""
        return self._cached(spec, temperature, max_tokens)

    def with_images(self, spec: str, temperature: float) -> Runnable:
        """The same, for messages that contain a picture."""
        return self.chat(spec, temperature)

    def raw(self, spec: str, temperature: float, max_tokens: int = DEFAULT_MAX_TOKENS) -> BaseChatModel:
        """One specific model, with no fallback."""
        provider, _, model = spec.partition(":")
        settings = self._settings
        common = {"model": model, "temperature": temperature, "max_retries": RETRIES}
        timeout = settings.llm_timeout_seconds
        if provider == "groq":
            if not settings.groq_api_key:
                raise not_configured("This AI model")
            from langchain_groq import ChatGroq

            extra = {"reasoning_effort": "low"} if "gpt-oss" in model else {}
            return ChatGroq(
                api_key=settings.groq_api_key, max_tokens=max_tokens, timeout=timeout, **common, **extra
            )
        if provider == "google":
            if not settings.google_api_key:
                raise not_configured("This AI model")
            from langchain_google_genai import ChatGoogleGenerativeAI

            return ChatGoogleGenerativeAI(
                google_api_key=settings.google_api_key,
                max_output_tokens=max_tokens,
                timeout=timeout,
                **common,
            )
        if provider == "openrouter":
            if not settings.openrouter_api_key:
                raise not_configured("This AI model")
            from langchain_openai import ChatOpenAI

            return ChatOpenAI(
                api_key=settings.openrouter_api_key,
                base_url="https://openrouter.ai/api/v1",
                max_tokens=max_tokens,
                timeout=timeout,
                **common,
            )
        raise not_configured(f"The model provider {provider!r}")

    def structured(self, spec: str, schema: type[BaseModel], temperature: float, max_tokens: int) -> Runnable:
        primary = self.raw(spec, temperature, max_tokens).with_structured_output(schema)
        backup = self._backup(spec, temperature, max_tokens)
        return primary.with_fallbacks([backup.with_structured_output(schema)]) if backup else primary

    def _with_fallback(self, spec: str, temperature: float, max_tokens: int) -> Runnable:
        primary = self.raw(spec, temperature, max_tokens)
        backup = self._backup(spec, temperature, max_tokens)
        return primary.with_fallbacks([backup]) if backup else primary

    def _backup(self, spec: str, temperature: float, max_tokens: int) -> BaseChatModel | None:
        """The fallback model or, for the fallback model itself, the chat model. Providers
        limit each model separately, so a different one often still answers."""
        settings = self._settings
        other = settings.fallback_model if spec != settings.fallback_model else settings.chat_model
        if other == spec:
            return None
        try:
            return self.raw(other, temperature, max_tokens)
        except Exception:
            return None  # an unusable backup must not disable a working primary

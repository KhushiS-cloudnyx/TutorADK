"""Reusable Ollama model settings and ADK LiteLLM connector."""

import math
import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv
from google.adk.models.lite_llm import LiteLlm

PROJECT_ROOT = Path(__file__).resolve().parents[1]
load_dotenv(PROJECT_ROOT / ".env", override=False)


@dataclass(frozen=True)
class OllamaSettings:
    """Connection settings for an Ollama-hosted model."""

    model_name: str
    api_base: str
    request_timeout_seconds: float = 600

    @classmethod
    def from_environment(cls) -> "OllamaSettings":
        model_name = os.getenv("OLLAMA_MODEL", "llama3.1:8b").strip()
        api_base = os.getenv("OLLAMA_API_BASE", "http://localhost:11434").strip()
        timeout_value = os.getenv("OLLAMA_REQUEST_TIMEOUT_SECONDS", "600").strip()
        if not model_name:
            raise ValueError("OLLAMA_MODEL must not be empty.")
        if not api_base:
            raise ValueError("OLLAMA_API_BASE must not be empty.")
        try:
            request_timeout_seconds = float(timeout_value)
        except ValueError as error:
            raise ValueError(
                "OLLAMA_REQUEST_TIMEOUT_SECONDS must be a positive number."
            ) from error
        if not math.isfinite(request_timeout_seconds) or request_timeout_seconds <= 0:
            raise ValueError(
                "OLLAMA_REQUEST_TIMEOUT_SECONDS must be a positive number."
            )
        return cls(
            model_name=model_name,
            api_base=api_base.rstrip("/"),
            request_timeout_seconds=request_timeout_seconds,
        )


def create_model(settings: OllamaSettings | None = None) -> LiteLlm:
    """Create the ADK LiteLLM connector for the configured Ollama model."""
    settings = settings or OllamaSettings.from_environment()
    os.environ.setdefault("OLLAMA_API_BASE", settings.api_base)
    return LiteLlm(
        model=f"ollama_chat/{settings.model_name}",
        api_base=settings.api_base,
    )

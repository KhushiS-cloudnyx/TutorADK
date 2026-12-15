"""Small JSON-response adapter for the configured Ollama model."""

import json
from typing import Any

from litellm import acompletion

from config.model_config import OllamaSettings


class ModelResponseError(RuntimeError):
    """Raised when the model does not return the requested JSON object."""


async def request_text(system_prompt: str, user_prompt: str) -> str:
    """Invoke the configured Ollama model for concise natural-language text."""
    settings = OllamaSettings.from_environment()
    response = await acompletion(
        model=f"ollama_chat/{settings.model_name}",
        api_base=settings.api_base,
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        temperature=0.2,
        max_tokens=768,
        timeout=settings.request_timeout_seconds,
        num_retries=0,
    )
    content = response.choices[0].message.content
    if not isinstance(content, str) or not content.strip():
        raise ModelResponseError("The Ollama model returned an empty response.")
    return content.strip()


async def request_json(system_prompt: str, user_prompt: str) -> dict[str, Any]:
    """Invoke the configured Ollama model and parse its JSON-object response."""
    settings = OllamaSettings.from_environment()
    response = await acompletion(
        model=f"ollama_chat/{settings.model_name}",
        api_base=settings.api_base,
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        response_format={"type": "json_object"},
        temperature=0.1,
        max_tokens=768,
        timeout=settings.request_timeout_seconds,
        num_retries=0,
    )
    content = response.choices[0].message.content
    if not isinstance(content, str) or not content.strip():
        raise ModelResponseError("The Ollama model returned an empty JSON response.")
    try:
        data = json.loads(content)
    except json.JSONDecodeError as error:
        raise ModelResponseError(
            "The Ollama model response was not valid JSON."
        ) from error
    if not isinstance(data, dict):
        raise ModelResponseError("The Ollama model response must be a JSON object.")
    return data

"""Ollama connectivity and configured-model availability checks."""

import json
from urllib.error import URLError
from urllib.request import urlopen

from config.model_config import OllamaSettings


class OllamaUnavailableError(RuntimeError):
    """Raised when Ollama cannot serve the configured model."""


def verify_ollama_model(
    settings: OllamaSettings | None = None,
    timeout: float = 5.0,
) -> list[str]:
    """Return installed Ollama model names or raise an actionable error."""
    settings = settings or OllamaSettings.from_environment()
    try:
        with urlopen(f"{settings.api_base}/api/tags", timeout=timeout) as response:
            payload = json.load(response)
    except (OSError, URLError, TimeoutError) as error:
        raise OllamaUnavailableError(
            f"Cannot connect to Ollama at {settings.api_base}: {error}"
        ) from error

    model_names = [
        model["name"] for model in payload.get("models", []) if "name" in model
    ]
    if settings.model_name not in model_names:
        available = ", ".join(model_names) if model_names else "none"
        raise OllamaUnavailableError(
            f"Model {settings.model_name!r} is not available at "
            f"{settings.api_base}. Available models: {available}."
        )
    return model_names


def main() -> None:
    """Check that the configured Ollama model is available."""
    settings = OllamaSettings.from_environment()
    models = verify_ollama_model(settings)
    print(f"Ollama is ready at {settings.api_base}; configured model: {settings.model_name}")
    print(f"Available models: {', '.join(models)}")


if __name__ == "__main__":
    main()

from unittest.mock import patch

import pytest

from config.model_config import (
    OllamaSettings,
    create_model,
)
from services.ollama_service import (
    OllamaUnavailableError,
    verify_ollama_model,
)


def test_settings_are_read_from_environment(monkeypatch):
    monkeypatch.setenv("OLLAMA_MODEL", "llama3.1:8b")
    monkeypatch.setenv("OLLAMA_API_BASE", "http://127.0.0.1:11434/")

    settings = OllamaSettings.from_environment()

    assert settings.model_name == "llama3.1:8b"
    assert settings.api_base == "http://127.0.0.1:11434"


def test_empty_model_name_is_rejected(monkeypatch):
    monkeypatch.setenv("OLLAMA_MODEL", " ")

    with pytest.raises(ValueError, match="OLLAMA_MODEL"):
        OllamaSettings.from_environment()


def test_invalid_request_timeout_is_rejected(monkeypatch):
    monkeypatch.setenv("OLLAMA_REQUEST_TIMEOUT_SECONDS", "0")

    with pytest.raises(ValueError, match="OLLAMA_REQUEST_TIMEOUT_SECONDS"):
        OllamaSettings.from_environment()


def test_model_uses_adk_ollama_chat_connector():
    settings = OllamaSettings("llama3.1:8b", "http://localhost:11434")
    with patch("config.model_config.LiteLlm") as lite_llm:
        create_model(settings)

    lite_llm.assert_called_once_with(
        model="ollama_chat/llama3.1:8b",
        api_base="http://localhost:11434",
    )


def test_missing_model_reports_available_models(monkeypatch):
    settings = OllamaSettings("missing:latest", "http://localhost:11434")

    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

    def fake_urlopen(*_args, **_kwargs):
        return Response()

    monkeypatch.setattr(
        "services.ollama_service.urlopen", fake_urlopen
    )
    monkeypatch.setattr(
        "services.ollama_service.json.load",
        lambda _response: {"models": [{"name": "llama3.1:8b"}]},
    )

    with pytest.raises(OllamaUnavailableError, match="llama3.1:8b"):
        verify_ollama_model(settings)


def test_unreachable_ollama_reports_connection_error(monkeypatch):
    settings = OllamaSettings("llama3.1:8b", "http://localhost:11434")

    def fail_to_connect(*_args, **_kwargs):
        raise OSError("connection refused")

    monkeypatch.setattr(
        "services.ollama_service.urlopen", fail_to_connect
    )

    with pytest.raises(OllamaUnavailableError, match="connection refused"):
        verify_ollama_model(settings)

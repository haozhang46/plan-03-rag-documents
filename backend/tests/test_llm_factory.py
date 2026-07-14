import pytest

from app.config import Settings, get_settings
from app.llm.factory import get_chat_model


def test_get_chat_model_openai(monkeypatch):
    get_settings.cache_clear()
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    monkeypatch.setenv("DEFAULT_LLM_PROVIDER", "openai")
    monkeypatch.setenv("DEFAULT_MODEL", "gpt-4o-mini")
    get_settings.cache_clear()

    model = get_chat_model("openai", "gpt-4o-mini")
    assert model.model_name == "gpt-4o-mini"


def test_get_chat_model_deepseek(monkeypatch):
    get_settings.cache_clear()
    monkeypatch.setenv("DEEPSEEK_API_KEY", "test-deepseek-key")
    monkeypatch.setenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com/v1")
    monkeypatch.setenv("LLM_THINKING_ENABLED", "true")
    monkeypatch.setenv("LLM_REASONING_EFFORT", "high")
    get_settings.cache_clear()

    model = get_chat_model("deepseek", "deepseek-v4-flash")
    assert model.model_name == "deepseek-v4-flash"
    assert str(model.api_base) == "https://api.deepseek.com/v1"
    assert model.openai_api_key.get_secret_value() == "test-deepseek-key"
    assert model.extra_body == {"thinking": {"type": "enabled"}}
    assert model.reasoning_effort == "high"


def test_get_chat_model_deepseek_thinking_disabled(monkeypatch):
    get_settings.cache_clear()
    monkeypatch.setenv("DEEPSEEK_API_KEY", "test-deepseek-key")
    monkeypatch.setenv("LLM_THINKING_ENABLED", "false")
    get_settings.cache_clear()

    model = get_chat_model("deepseek", "deepseek-v4-flash")
    assert model.extra_body == {"thinking": {"type": "disabled"}}


def test_get_chat_model_deepseek_missing_key(monkeypatch):
    monkeypatch.setattr(
        "app.llm.factory.get_settings",
        lambda: Settings(_env_file=None, deepseek_api_key=None),
    )

    with pytest.raises(ValueError, match="DEEPSEEK_API_KEY not set"):
        get_chat_model("deepseek", "deepseek-chat")


def test_unknown_provider_raises():
    get_settings.cache_clear()
    with pytest.raises(ValueError, match="Unknown provider"):
        get_chat_model("invalid", "x")

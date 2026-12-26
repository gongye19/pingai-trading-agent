from pathlib import Path

import pytest

from app import agent


@pytest.fixture
def model_config(monkeypatch, tmp_path):
    for name in (
        "GLM_ENV_FILE",
        "GLM_PROFILE",
        "LLM_MODEL",
        "LLM_API_KEY",
        "LLM_BASE_URL",
        "LLM_CODING_MODEL",
        "LLM_CODING_API_KEY",
        "LLM_CODING_BASE_URL",
    ):
        monkeypatch.delenv(name, raising=False)
    shared = tmp_path / "shared"
    shared.write_text(
        "LLM_MODEL=glm-5.2\nLLM_API_KEY=standard-test\n"
        "LLM_BASE_URL=https://standard.invalid/v4\n"
        "LLM_CODING_MODEL=glm-5.2\nLLM_CODING_API_KEY=coding-test\n"
        "LLM_CODING_BASE_URL=https://coding.invalid/v4\n"
    )
    local = tmp_path / ".env"
    local.write_text(f"GLM_ENV_FILE={shared}\n")
    monkeypatch.setattr(agent, "__file__", str(tmp_path / "app" / "agent.py"))
    agent.config.cache_clear()
    agent.assistant.cache_clear()
    yield local
    agent.config.cache_clear()
    agent.assistant.cache_clear()


def test_coding_profile_uses_own_credentials_and_explicit_model(model_config: Path):
    with model_config.open("a") as f:
        f.write("GLM_PROFILE=coding\nLLM_MODEL=glm-5.4\n")
    assert agent.config() == ("glm-5.4", "coding-test", "https://coding.invalid/v4")
    model = agent.assistant()
    assert model.model.model_name == "glm-5.4"
    assert model.model_settings["extra_body"]["thinking"] == {"type": "enabled"}


def test_missing_coding_key_never_uses_standard_key(model_config, monkeypatch):
    monkeypatch.setenv("GLM_PROFILE", "coding")
    monkeypatch.setenv("LLM_API_KEY", "standard-test")
    model_config.write_text("LLM_MODEL=glm-5.4\n")
    assert not agent.config()[1]
    with pytest.raises(RuntimeError, match="not configured"):
        agent.assistant()


def test_standard_keeps_its_original_credentials(model_config):
    assert agent.config() == ("glm-5.2", "standard-test", "https://standard.invalid/v4")


def test_invalid_profile_does_not_fall_back(model_config, monkeypatch):
    monkeypatch.setenv("GLM_PROFILE", "unknown")
    with pytest.raises(ValueError, match="GLM_PROFILE"):
        agent.config()

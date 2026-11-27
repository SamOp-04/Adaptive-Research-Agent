from backend.config.settings import Settings


def test_groq_model_defaults_to_gpt_oss_120b(monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.delenv("GROQ_MODEL", raising=False)

    settings = Settings(_env_file=None)

    assert settings.groq_api_key is None
    assert settings.groq_model_name == "openai/gpt-oss-120b"


def test_groq_settings_read_api_key_and_model_from_environment(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "test-api-key")
    monkeypatch.setenv("GROQ_MODEL", "test/model")

    settings = Settings(_env_file=None)

    assert settings.groq_api_key == "test-api-key"
    assert settings.groq_model_name == "test/model"

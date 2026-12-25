from logistics.application import DEFAULT_CORS_ORIGINS, cors_origins


def test_default_origins_when_env_unset(monkeypatch):
    monkeypatch.delenv("EXT_CORS_ORIGINS", raising=False)
    assert cors_origins() == DEFAULT_CORS_ORIGINS
    assert "http://localhost:5173" in DEFAULT_CORS_ORIGINS


def test_origins_from_env_comma_separated(monkeypatch):
    monkeypatch.setenv("EXT_CORS_ORIGINS", " https://a.example.com , https://b.example.com/ ,,")
    assert cors_origins() == ["https://a.example.com", "https://b.example.com"]


def test_blank_env_falls_back_to_default(monkeypatch):
    monkeypatch.setenv("EXT_CORS_ORIGINS", "  ")
    assert cors_origins() == DEFAULT_CORS_ORIGINS

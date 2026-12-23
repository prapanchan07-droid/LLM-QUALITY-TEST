from app.config import Settings


def test_reads_env_file_and_hides_secrets(tmp_path, monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    env = tmp_path / ".env"
    env.write_text("DATABASE_URL=postgresql://u:not-real@localhost/db\n")

    settings = Settings(_env_file=env)

    assert settings.database_url.get_secret_value().endswith("@localhost/db")
    assert "not-real" not in repr(settings)

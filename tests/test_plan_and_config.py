import pytest

from botplatform import config, envtemplate
from botplatform.plan import Plan, detect_plan


def test_not_on_heroku_is_free():
    result = detect_plan({})
    assert result.plan is Plan.FREE
    assert result.reason == "tidak berjalan di Heroku"


def test_heroku_without_api_key_is_free():
    result = detect_plan({"DYNO": "worker.1", "HEROKU_APP_NAME": "botku"})
    assert result.plan is Plan.FREE
    assert "HEROKU_API_KEY" in result.reason


def test_heroku_check_not_built_yet_stays_free():
    result = detect_plan({"DYNO": "worker.1", "HEROKU_APP_NAME": "botku", "HEROKU_API_KEY": "k"})
    assert result.plan is Plan.FREE


def test_plan_limits():
    assert Plan.FREE.max_per_category == 1
    assert Plan.PAID.max_per_category == 3


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("API_ID", "0"),
        ("API_ID", "12a"),
        ("BOTLOG_CHATID", "1001473548000"),
        ("FILESTORE_CHANNEL_ID", "-1234"),
        ("SUDO_USERS", "123 abc"),
        ("YT_PROXY", "proxy.local:8080"),
        ("FILESTORE_PUBLIC_UPLOAD", "ya"),
        ("STRING_SESSION", "pendek"),
    ],
)
def test_validators_reject_bad_values(name, value):
    with pytest.raises(config.ConfigError):
        config.VARS_BY_NAME[name].validate(value)


def test_validators_normalise():
    assert config.VARS_BY_NAME["SUDO_USERS"].validate("  1   2 ") == "1 2"
    assert config.VARS_BY_NAME["FILESTORE_PUBLIC_UPLOAD"].validate("TRUE") == "true"


def test_spec_for_numbered_names():
    assert config.spec_for("GUARD_BOT_TOKEN_2").name == "GUARD_BOT_TOKEN"
    assert config.spec_for("STRING_SESSION_3").name == "STRING_SESSION"
    assert config.spec_for("API_ID_2") is None  # variabel umum tidak bernomor
    assert config.spec_for("GUARD_BOT_TOKEN_1") is None
    assert config.spec_for("TIDAK_ADA") is None


def test_secret_values_only_secrets(full_env):
    secrets = config.secret_values({**full_env, "GUARD_BOT_TOKEN_2": "7000000009:AAZ" + "z" * 32})
    assert full_env["API_HASH"] in secrets
    assert full_env["STRING_SESSION"] in secrets
    assert "7000000009:AAZ" + "z" * 32 in secrets
    assert full_env["OWNER_ID"] not in secrets


def test_env_example_matches_var_list():
    with open(".env.example", encoding="utf-8") as fh:
        assert fh.read() == envtemplate.render()


def test_every_var_is_in_template():
    text = envtemplate.render()
    for spec in config.VARS:
        assert f"\n{spec.name}=" in text


def test_every_category_has_a_bot_package():
    from pathlib import Path

    root = Path(__file__).resolve().parents[1] / "botplatform" / "bots"
    for category in config.CATEGORIES:
        handlers = root / category / "handlers.py"
        assert (root / category / "__init__.py").is_file(), f"paket bots/{category} belum ada"
        assert "def register(" in handlers.read_text(encoding="utf-8")

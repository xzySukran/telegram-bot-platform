from conftest import TOKENS

from botplatform.activation import resolve
from botplatform.plan import Plan


def keys(result):
    return [b.key for b in result.bots]


def reasons(result):
    return {(s.category, s.index): s.reason for s in result.skipped}


def test_only_sticker_filled_runs_only_sticker(common_env):
    env = {**common_env, "STICKER_BOT_TOKEN": TOKENS["sticker"]}
    result = resolve(env, Plan.FREE)
    assert result.ok
    assert keys(result) == ["sticker"]
    r = reasons(result)
    assert r[("guard", 1)] == "tidak diisi"
    assert r[("music", 1)] == "tidak diisi"
    assert r[("filestore", 1)] == "tidak diisi"
    assert not any(s.warn for s in result.skipped)


def test_all_filled_runs_four_bots(full_env):
    result = resolve(full_env, Plan.FREE)
    assert keys(result) == ["guard", "sticker", "music", "filestore"]
    assert result.skipped == []


def test_partial_music_is_skipped_with_missing_names(common_env):
    env = {**common_env, "MUSIC_BOT_TOKEN": TOKENS["music"]}
    result = resolve(env, Plan.FREE)
    assert "music" not in keys(result)
    skipped = next(s for s in result.skipped if s.category == "music")
    assert skipped.warn
    assert skipped.reason == "variabel kurang: STRING_SESSION"


def test_free_plan_ignores_second_bot_of_same_category(full_env):
    env = {**full_env, "GUARD_BOT_TOKEN_2": "7000000009:AAZ" + "z" * 32}
    result = resolve(env, Plan.FREE)
    assert keys(result).count("guard") == 1
    assert "guard-2" not in keys(result)
    assert reasons(result)[("guard", 2)] == "plan gratis hanya bisa 1 bot per kategori"


def test_paid_plan_allows_up_to_three(full_env):
    env = {
        **full_env,
        "GUARD_BOT_TOKEN_2": "7000000009:AAZ" + "z" * 32,
        "GUARD_BOT_TOKEN_3": "7000000010:AAY" + "y" * 32,
        "GUARD_BOT_TOKEN_4": "7000000011:AAX" + "w" * 32,
    }
    result = resolve(env, Plan.PAID)
    assert [k for k in keys(result) if k.startswith("guard")] == ["guard", "guard-2", "guard-3"]
    assert "melebihi batas 3" in reasons(result)[("guard", 4)]


def test_duplicate_token_rejected(full_env):
    env = {**full_env, "STICKER_BOT_TOKEN": TOKENS["guard"]}
    result = resolve(env, Plan.FREE)
    assert "sticker" not in keys(result)
    assert "token sama dengan bot Guard" in reasons(result)[("sticker", 1)]


def test_invalid_token_skips_bot(common_env):
    env = {**common_env, "GUARD_BOT_TOKEN": "bukan-token"}
    result = resolve(env, Plan.FREE)
    assert keys(result) == []
    assert reasons(result)[("guard", 1)].startswith("tidak valid: GUARD_BOT_TOKEN")


def test_missing_common_vars_blocks_start(full_env):
    env = dict(full_env)
    del env["BOTLOG_CHATID"]
    env["API_HASH"] = "pendek"
    result = resolve(env, Plan.FREE)
    assert not result.ok
    assert "BOTLOG_CHATID kosong" in result.common_errors
    assert any(e.startswith("API_HASH tidak valid") for e in result.common_errors)


def test_basic_group_log_chat_gives_warning(full_env):
    env = {**full_env, "BOTLOG_CHATID": "-4567"}
    result = resolve(env, Plan.FREE)
    assert result.ok
    assert any("supergroup" in w for w in result.common_warnings)


def test_optional_values_default_and_invalid_fallback(full_env):
    env = {**full_env, "FILESTORE_AUTO_DELETE": "abc"}
    result = resolve(env, Plan.FREE)
    fs = next(b for b in result.bots if b.category == "filestore")
    assert fs.values["FILESTORE_AUTO_DELETE"] == "0"
    assert fs.values["FILESTORE_PUBLIC_UPLOAD"] == "false"
    assert any("FILESTORE_AUTO_DELETE" in w for w in result.common_warnings)


def test_whitespace_only_counts_as_empty(common_env):
    env = {**common_env, "GUARD_BOT_TOKEN": "   "}
    result = resolve(env, Plan.FREE)
    assert reasons(result)[("guard", 1)] == "tidak diisi"

from conftest import SESSION, TOKENS

import setup as wizard
from botplatform import envfile, envtemplate, report
from botplatform.activation import resolve
from botplatform.plan import Plan, PlanResult


def scripted(answers):
    it = iter(answers)
    return lambda prompt: next(it)


def test_wizard_enables_only_chosen_bots(common_env):
    answers = [
        common_env["API_ID"], common_env["API_HASH"], common_env["OWNER_ID"], common_env["BOTLOG_CHATID"],
        "",                       # SUDO_USERS dilewati
        "n",                      # Guard
        "y", TOKENS["sticker"],   # Stiker
        "y", TOKENS["music"], SESSION, "",  # Music (YT_PROXY dilewati)
        "n",                      # File Store
    ]
    ask = scripted(answers)
    values = wizard.run_wizard({}, ask=ask, secret_ask=ask, out=lambda _: None)
    result = resolve(values, Plan.FREE)
    assert [b.key for b in result.bots] == ["sticker", "music"]
    assert values["GUARD_BOT_TOKEN"] == ""


def test_wizard_retries_invalid_and_keeps_existing(common_env):
    existing = {**common_env, "GUARD_BOT_TOKEN": TOKENS["guard"], "GUARD_BOT_TOKEN_2": TOKENS["sticker"]}
    answers = [
        "abc", "",                # API_ID salah lalu Enter = pakai nilai lama
        "", "", "", "",           # API_HASH, OWNER_ID, BOTLOG_CHATID, SUDO_USERS
        "",                       # Guard: default Y karena sudah terisi
        "",                       # GUARD_BOT_TOKEN: pakai lama
        "n", "n", "n",            # Stiker, Music, File Store
    ]
    out = []
    ask = scripted(answers)
    values = wizard.run_wizard(existing, ask=ask, secret_ask=ask, out=out.append)
    assert values["API_ID"] == common_env["API_ID"]
    assert values["GUARD_BOT_TOKEN"] == TOKENS["guard"]
    assert "GUARD_BOT_TOKEN_2" not in values  # bot tambahan dibuang di plan gratis
    assert any("Tidak valid" in line for line in out)


def test_wizard_output_roundtrips_through_envfile(tmp_path, full_env):
    path = tmp_path / ".env"
    path.write_text(envtemplate.render(full_env), encoding="utf-8")
    read = envfile.read(path)
    for key, value in full_env.items():
        assert read[key] == value


def test_startup_summary_text(common_env):
    env = {**common_env, "STICKER_BOT_TOKEN": TOKENS["sticker"], "MUSIC_BOT_TOKEN": TOKENS["music"],
           "GUARD_BOT_TOKEN_2": TOKENS["guard"]}
    act = resolve(env, Plan.FREE)
    plan = PlanResult(Plan.FREE, "tidak berjalan di Heroku")
    statuses = [report.BotStatus("sticker", "Stiker", True, username="stikerku_bot")]
    text = report.startup_summary(plan, act, statuses)
    assert "Plan: Gratis (tidak berjalan di Heroku)." in text
    assert "Aktif: Stiker (@stikerku_bot)." in text
    assert "Music (variabel kurang: STRING_SESSION)" in text
    assert "Guard (tidak diisi)" in text
    assert "Guard 2 (plan gratis hanya bisa 1 bot per kategori)" in text


def test_bots_panel_lists_every_category(full_env):
    act = resolve(full_env, Plan.FREE)
    plan = PlanResult(Plan.FREE, "tidak berjalan di Heroku")
    statuses = [report.BotStatus(b.key, b.title, b.key != "music", error="" if b.key != "music" else "x")
                for b in act.bots]
    text = report.bots_panel(plan, act, statuses)
    for title in ("[Guard]", "[Stiker]", "[Music]", "[File Store]"):
        assert title in text
    assert "Music: gagal: x" in text
    assert "maksimal 1 bot per kategori" in text

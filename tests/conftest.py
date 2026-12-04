import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

TOKENS = {
    "guard": "7000000000:AAH" + "a" * 32,
    "sticker": "7000000001:AAF" + "b" * 32,
    "music": "7000000002:AAE" + "c" * 32,
    "filestore": "7000000003:AAG" + "d" * 32,
}
SESSION = "BQA" + "x" * 300


@pytest.fixture
def common_env() -> dict[str, str]:
    return {
        "API_ID": "1234567",
        "API_HASH": "0123456789abcdef0123456789abcdef",
        "OWNER_ID": "123456789",
        "BOTLOG_CHATID": "-1001473548000",
    }


@pytest.fixture
def full_env(common_env) -> dict[str, str]:
    return {
        **common_env,
        "GUARD_BOT_TOKEN": TOKENS["guard"],
        "STICKER_BOT_TOKEN": TOKENS["sticker"],
        "MUSIC_BOT_TOKEN": TOKENS["music"],
        "STRING_SESSION": SESSION,
        "FILESTORE_BOT_TOKEN": TOKENS["filestore"],
        "FILESTORE_CHANNEL_ID": "-1009876543000",
    }


@pytest.fixture(autouse=True)
def _normal_memory(monkeypatch):
    """Tes tidak boleh bergantung pada batas RAM mesin yang menjalankannya."""
    monkeypatch.setenv("LOW_MEMORY", "false")

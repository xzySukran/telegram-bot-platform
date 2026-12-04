import asyncio

from botplatform import memory
from botplatform.bots.music import youtube


def test_low_memory_from_cgroup(tmp_path):
    v2 = tmp_path / "memory.max"
    v2.write_text("268435456\n")  # 256 MB
    assert memory.limit_bytes((v2,)) == 268435456
    assert memory.low_memory({}, (v2,))
    v2.write_text("max\n")
    assert memory.limit_bytes((v2,)) is None
    assert not memory.low_memory({}, (v2,))


def test_low_memory_env_override(tmp_path):
    missing = (tmp_path / "nope",)
    assert not memory.low_memory({}, missing)
    assert memory.low_memory({"LOW_MEMORY": "true"}, missing)
    big = tmp_path / "limit"
    big.write_text(str(128 * 1024 * 1024))
    assert not memory.low_memory({"LOW_MEMORY": "false"}, (big,))


def test_v1_unlimited_is_none(tmp_path):
    v1 = tmp_path / "memory.limit_in_bytes"
    v1.write_text("9223372036854771712")
    assert memory.limit_bytes((v1,)) is None


def test_play_reuses_stream_url_from_resolve(tmp_path, monkeypatch):
    yt = youtube.YouTube(tmp_path)
    calls = []

    def fake_extract(url, playlist):
        calls.append(url)
        return {"id": "abcdefghijk", "title": "Lagu", "duration": 100, "url": "https://audio/1"}

    monkeypatch.setattr(yt, "_extract", fake_extract)

    async def scenario():
        [track] = await yt.resolve("https://youtu.be/abcdefghijk", 10)
        first = await yt.stream_url(track.url)
        second = await yt.stream_url(track.url)  # cache sekali pakai: diambil ulang
        return first, second

    first, second = asyncio.run(scenario())
    assert first == second == "https://audio/1"
    assert len(calls) == 2  # resolve + pengambilan ulang kedua, bukan 3

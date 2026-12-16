import shutil
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import main
from app.audio import get_duration

client = TestClient(main.app)


def test_same_origin_frontend():
    for url, path in {
        "/": "frontend/index.html",
        "/script.js": "frontend/script.js",
        "/style.css": "static/style.css",
        "/favicon.ico": "static/favicon.ico",
    }.items():
        res = client.get(url)
        assert res.status_code == 200
        assert res.content == Path(path).read_bytes()


@pytest.mark.skipif(
    not shutil.which("ffmpeg") or not shutil.which("ffprobe"), reason="requires FFmpeg"
)
@pytest.mark.parametrize(
    "container,name", [("mp3", "mix.mp3"), ("ipod", "mix.mp3"), ("ipod", "song.m4a")]
)
@pytest.mark.parametrize("smart", [False, True])
def test_real_merge_and_audio_seek(tmp_path, monkeypatch, container, name, smart):
    mixes = tmp_path / "mixes"
    mixes.mkdir()
    monkeypatch.setattr(main, "TEMP_DIR", mixes)
    files = []
    for frequency, duration, fmt, filename in [
        (440, 5, "mp3", "mix.mp3"),
        (660, 2, container, name),
    ]:
        track = tmp_path / f"{frequency}.{'m4a' if fmt == 'ipod' else 'mp3'}"
        subprocess.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-f",
                "lavfi",
                "-i",
                f"sine=frequency={frequency}:duration={duration}",
                "-f",
                fmt,
                str(track),
            ],
            check=True,
        )
        mime = "audio/mp4" if filename.endswith(".m4a") else "audio/mpeg"
        files.append(("files", (filename, track.read_bytes(), mime)))

    res = client.post("/api/merge", files=files, data={"use_smart": str(smart)})
    assert res.status_code == 200
    sid = res.json()["session_id"]
    times = client.get(f"/api/timestamps/{sid}").json()
    assert [t["track"] for t in times] == ["mix.mp3", name]
    assert times[1]["start"] == pytest.approx(4, abs=0.15)
    assert times[0]["overlap"] == pytest.approx(1, abs=0.1)
    assert get_duration(mixes / sid / "mix.mp3") == pytest.approx(6, abs=0.15)
    assert len(list(mixes.rglob("*.mp3"))) == 1
    url = f"/api/download/{sid}"
    mp3 = client.get(url)
    assert mp3.headers["content-type"] == "audio/mpeg"
    part = client.get(url, headers={"Range": "bytes=0-63"})
    assert part.status_code == 206
    assert part.content == mp3.content[:64]


def test_bad_track_message_identifies_position(monkeypatch):
    def fake_duration(path):
        if path.stem == "1":
            raise ValueError("N/A")
        return 45

    monkeypatch.setattr("app.audio.get_duration", fake_duration)
    files = [("files", ("track.mp3", b"sample", "audio/mpeg"))] * 2
    response = client.post("/api/merge", files=files)
    assert response.status_code == 400
    assert "№2" in response.json()["error"]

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
def test_real_merge_and_audio_seek(tmp_path, monkeypatch):
    mixes = tmp_path / "mixes"
    mixes.mkdir()
    monkeypatch.setattr(main, "TEMP_DIR", mixes)
    files = []
    for frequency, duration in [(440, 5), (660, 2)]:
        track = tmp_path / f"{frequency}.mp3"
        subprocess.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-f",
                "lavfi",
                "-i",
                f"sine=frequency={frequency}:duration={duration}",
                str(track),
            ],
            check=True,
        )
        files.append(("files", ("mix.mp3", track.read_bytes(), "audio/mpeg")))

    res = client.post("/api/merge", files=files)
    assert res.status_code == 200
    sid = res.json()["session_id"]
    times = client.get(f"/api/timestamps/{sid}").json()
    assert [t["track"] for t in times] == ["mix.mp3", "mix.mp3"]
    assert times[1]["start"] == pytest.approx(4, abs=0.15)
    assert get_duration(mixes / sid / "mix.mp3") == pytest.approx(6, abs=0.15)
    assert len(list(mixes.rglob("*.mp3"))) == 1
    url = f"/api/download/{sid}"
    mp3 = client.get(url)
    assert mp3.headers["content-type"] == "audio/mpeg"
    part = client.get(url, headers={"Range": "bytes=0-63"})
    assert part.status_code == 206
    assert part.content == mp3.content[:64]

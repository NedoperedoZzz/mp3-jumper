from pathlib import Path

import pytest

from app.audio import merge_audio
from app.transitions import Edge, analyze, transition


def test_quick_mode_skips_analysis(mocker):
    mocker.patch("app.audio.get_duration", return_value=180.0)
    read = mocker.patch("app.audio.read_edge")
    run = mocker.patch("app.audio.subprocess.run")
    tracks = merge_audio([Path("a.mp3"), Path("b.mp3")], Path("out.mp3"))
    read.assert_not_called()
    assert tracks[1]["start"] == 177
    assert "c1=tri:c2=tri" in " ".join(run.call_args.args[0])


def test_beat_and_silence():
    samples = [0.0] * 100 + [float(i % 50 < 5) for i in range(1000)]
    edge = analyze(samples, tail=False)
    assert edge.period == 0.5
    assert edge.silence == pytest.approx(0.92)
    assert edge.offset == pytest.approx(0.08)
    assert analyze([0.0] * 700, tail=True) == Edge()


def test_overlap_aligns_compatible_beats():
    a, b = Edge(0, 0.5, 0.15), Edge(0, 0.5, 0.25)
    duration, aligned = transition(a, b, 7)
    assert aligned and duration == pytest.approx(3.9)
    assert transition(a, Edge(0, 0.4), 7) == (2, False)
    assert transition(a, Edge(), 7) == (4.5, False)
    assert transition(a, b, 0.5) == (0.5, False)


def test_pair_specific_limits_and_fallback(mocker):
    mocker.patch("app.audio.get_duration", side_effect=[2, 20, 40])
    mocker.patch("app.audio.read_edge", return_value=Edge())
    run = mocker.patch("app.audio.subprocess.run")
    tracks = merge_audio(
        [Path("a.mp3"), Path("b.mp3"), Path("c.mp3")], Path("mix.mp3"), use_smart=True
    )
    assert [t["start"] for t in tracks] == [0, 1, 16.5]
    assert [t.get("overlap") for t in tracks] == [1, 4.5, None]
    assert "c1=qsin:c2=qsin" in " ".join(run.call_args.args[0])

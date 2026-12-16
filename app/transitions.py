"""Подбор длительности перехода по коротким отрывкам двух треков."""

import math
import subprocess
from array import array
from dataclasses import dataclass
from pathlib import Path

INPUT_OPTIONS = ("-protocol_whitelist", "file", "-format_whitelist", "mp3,mov")
WINDOW = 12
FPS = 100
RATE = 4000


@dataclass(frozen=True)
class Edge:
    silence: float = 0.0
    period: float = 0.0
    offset: float = 0.0


def analyze(levels: list[float], tail: bool) -> Edge:
    """Уровни за каждые 10 мс. Смещение доли измеряется от края после обрезки."""
    peak = max(levels, default=0)
    if peak < 0.001:
        return Edge()
    scan = reversed(levels) if tail else iter(levels)
    quiet = next(i for i, v in enumerate(scan) if v >= max(0.001, peak * 0.015))
    # Оставляем небольшой запас, чтобы не срезать атаку ноты.
    cut = min(4.0, max(0, quiet / FPS - 0.08))
    if len(levels) < 3 * FPS:
        return Edge(cut)

    # Ищем повторяющиеся атаки. Если уверенного ритма нет, BPM не угадываем.
    onset = [0.0] + [max(0, b - a - peak * 0.03) for a, b in zip(levels, levels[1:])]
    pulses = [i for i, v in enumerate(onset) if v >= peak * 0.1]
    if len(pulses) < 4:
        return Edge(cut)
    energy = sum(x * x for x in onset)
    scores = []
    for lag in range(33, 87):  # примерно 70–180 ударов в минуту
        score = sum(onset[i] * onset[i - lag] for i in pulses if i >= lag)
        scores.append((score / energy, lag))
    score, lag = max(scores)
    if score < 0.22:
        return Edge(cut)

    # Выбираем фазу с наибольшим суммарным весом атак в окне.
    grid = [0.0] * lag
    for i in pulses:
        grid[i % lag] += onset[i]
    phase = max(range(lag), key=grid.__getitem__)
    distance = len(levels) - phase if tail else phase
    return Edge(cut, lag / FPS, ((distance - round(cut * FPS)) % lag) / FPS)


def read_edge(path: Path, duration: float, tail: bool) -> Edge:
    """Декодируем не более 12 секунд моно, без загрузки целого трека в память."""
    seek = ["-ss", f"{duration - WINDOW:.3f}"] if tail and duration > WINDOW else []
    cmd = [
        "ffmpeg",
        "-nostdin",
        "-v",
        "error",
        *INPUT_OPTIONS,
        *seek,
        "-i",
        str(path),
        "-t",
        str(WINDOW),
        "-map",
        "0:a:0",
        "-ac",
        "1",
        "-ar",
        str(RATE),
        "-f",
        "s16le",
        "pipe:1",
    ]
    try:
        pcm = array("h", subprocess.run(cmd, check=True, capture_output=True).stdout)
    except subprocess.CalledProcessError:
        return Edge()
    hop = RATE // FPS
    levels = [
        math.sqrt(sum(x * x for x in pcm[i : i + hop]) / hop) / 32768
        for i in range(0, len(pcm) - hop + 1, hop)
    ]
    edge = analyze(levels, tail)
    return edge if edge.silence < duration / 4 else Edge()


def transition(left: Edge, right: Edge, limit: float) -> tuple[float, bool]:
    """Совмещаем сетки близких темпов без растяжения и изменения тональности."""
    if not left.period or not right.period:
        return min(4.5, limit), False
    period = (left.period + right.period) / 2
    if abs(left.period - right.period) > period * 0.06:
        return min(2.0, limit), False
    target = min(6.0, 8 * period, limit)
    offset = left.offset + right.offset
    beats = round((target - offset) / period)
    overlap = offset + beats * period
    if overlap > min(limit, 6.0):
        overlap -= period
    if overlap < 2 * period:
        return target, False
    return overlap, True

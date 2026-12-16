import json
import math
import subprocess
from pathlib import Path

from app.transitions import INPUT_OPTIONS, Edge, read_edge, transition


class InvalidTrack(ValueError):
    """Не удалось прочитать аудиодорожку одного из входных файлов."""


def get_duration(file_path: Path) -> float:
    """Получает длительность аудиофайла в секундах через ffprobe."""
    cmd = [
        "ffprobe",
        *INPUT_OPTIONS,
        "-v",
        "error",
        "-select_streams",
        "a:0",
        "-show_entries",
        "stream=codec_type:format=duration",
        "-of",
        "json",
        str(file_path),
    ]
    result = subprocess.run(cmd, capture_output=True, check=True)
    info = json.loads(result.stdout)
    duration = float(info.get("format", {}).get("duration", 0))
    if not info.get("streams") or not math.isfinite(duration) or duration <= 0:
        raise ValueError("Нет аудиодорожки с известной длительностью")
    return duration


def _merge_ffmpeg(
    input_files: list[Path], output_file: Path, cuts, overlaps, smart: bool
):
    cmd = ["ffmpeg", "-nostdin", "-v", "error", "-y"]
    for f in input_files:
        cmd.extend([*INPUT_OPTIONS, "-i", str(f)])

    if len(input_files) == 1:
        # Даже если на входе M4A, результат должен быть настоящим MP3.
        cmd.extend(["-map", "0:a:0", str(output_file)])
        subprocess.run(cmd, check=True, capture_output=True)
        return

    filters = []
    inputs = []
    for i, (start, end) in enumerate(cuts):
        source = f"[{i}:a:0]"
        if smart:
            # Единая частота нужна для совпадения длительностей на стыках.
            filters.append(
                f"{source}atrim=start={start:.3f}:end={end:.3f},"
                f"asetpts=PTS-STARTPTS,aresample=44100,"
                f"aformat=channel_layouts=stereo[in{i}]"
            )
            source = f"[in{i}]"
        inputs.append(source)

    current = inputs[0]
    curve = "qsin" if smart else "tri"
    for i, overlap in enumerate(overlaps, 1):
        output = f"[mix{i}]"
        filters.append(
            f"{current}{inputs[i]}acrossfade=d={overlap:.4f}:c1={curve}:c2={curve}"
            f"{output}"
        )
        current = output
    if smart:
        filters.append(f"{current}alimiter=limit=0.97:level=false:latency=1[out]")
        current = "[out]"
    cmd.extend(
        ["-filter_complex", ";".join(filters), "-map", current, str(output_file)]
    )
    subprocess.run(cmd, check=True, capture_output=True)


def merge_audio(
    input_files: list[Path],
    output_file: Path,
    crossfade_sec: float = 3.0,
    use_smart: bool = False,
) -> list[dict]:
    if not input_files:
        raise ValueError("Список файлов пуст")

    # Считаем тайм-коды
    timestamps = []
    current_time = 0.0
    durations = []
    for index, path in enumerate(input_files, start=1):
        try:
            durations.append(get_duration(path))
        except (ValueError, subprocess.CalledProcessError) as exc:
            if isinstance(exc, subprocess.CalledProcessError) and exc.returncode < 0:
                raise
            raise InvalidTrack(
                f"Не удалось прочитать трек №{index}. "
                "Проверьте файл или экспортируйте его в MP3 или M4A."
            ) from exc
    cuts = [(0.0, d) for d in durations]
    overlaps = [min(crossfade_sec, min(durations) / 2)] * (len(input_files) - 1)
    aligned = [False] * len(overlaps)
    if use_smart and len(input_files) > 1:
        heads = [Edge()]
        tails = []
        for i, (path, duration) in enumerate(zip(input_files, durations)):
            if i:
                heads.append(read_edge(path, duration, tail=False))
            if i < len(input_files) - 1:
                tails.append(read_edge(path, duration, tail=True))
        tails.append(Edge())
        cuts = [
            (head.silence, d - tail.silence)
            for head, d, tail in zip(heads, durations, tails)
        ]
        lengths = [end - start for start, end in cuts]
        for i in range(len(overlaps)):
            limit = min(lengths[i], lengths[i + 1]) / 2
            overlaps[i], aligned[i] = transition(tails[i], heads[i + 1], limit)

    for i, (path, (start, end)) in enumerate(zip(input_files, cuts)):
        end_time = current_time + end - start
        row = {
            "track": path.name,
            "start": round(current_time, 1),
            "end": round(end_time, 1),
        }
        if i < len(overlaps):
            row["overlap"] = round(overlaps[i], 2)
            row["aligned"] = aligned[i]
            current_time = end_time - overlaps[i]
        timestamps.append(row)

    _merge_ffmpeg(input_files, output_file, cuts, overlaps, use_smart)
    return timestamps

import json
import math
import subprocess
from pathlib import Path

# Пытаемся импортировать pycrossfade, если она установлена
try:
    from pycrossfade.song import Song
    from pycrossfade.transition import crossfade_multiple
    from pycrossfade.utils import save_audio

    HAS_PYCROSSFADE = True
except ImportError:
    HAS_PYCROSSFADE = False


# FFmpeg определяет тип по содержимому. Например, M4A может называться .mp3.
INPUT_OPTIONS = ("-protocol_whitelist", "file", "-format_whitelist", "mp3,mov")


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


def _merge_with_pycrossfade(
    input_files: list[Path], output_file: Path, crossfade_sec: float
) -> bool:
    """Пытается склеить треки через pyCrossfade (beat-matching + EQ)."""
    if not HAS_PYCROSSFADE:
        return False

    try:
        song_list = [Song(str(f)) for f in input_files]
        min_duration = min(get_duration(f) for f in input_files)
        safe_fade = min(crossfade_sec, min_duration / 2)

        output_audio = crossfade_multiple(
            song_list, len_crossfade=safe_fade, len_time_stretch=safe_fade
        )
        save_audio(output_audio, str(output_file))
        return True
    except Exception as e:
        print(f"[pyCrossfade fallback] {type(e).__name__}: {e}")
        return False


def _merge_with_ffmpeg_fallback(
    input_files: list[Path], output_file: Path, crossfade_sec: float
):
    """Надёжный fallback через чистый FFmpeg, если pyCrossfade не сработал."""
    cmd = ["ffmpeg", "-nostdin", "-v", "error", "-y"]
    for f in input_files:
        cmd.extend([*INPUT_OPTIONS, "-i", str(f)])

    if len(input_files) == 1:
        # Даже если на входе M4A, результат должен быть настоящим MP3.
        cmd.extend(["-map", "0:a:0", str(output_file)])
        subprocess.run(cmd, check=True, capture_output=True)
        return

    filter_parts = []
    for i in range(1, len(input_files)):
        in1 = f"[{i-1}:a]" if i == 1 else f"[a{i-1}]"
        in2 = f"[{i}:a]"
        out = f"[a{i}]"
        filter_parts.append(
            f"{in1}{in2}acrossfade=d={crossfade_sec:.2f}:c1=tri:c2=tri{out}"
        )

    filter_str = ";".join(filter_parts)
    cmd.extend(
        [
            "-filter_complex",
            filter_str,
            "-map",
            f"[a{len(input_files)-1}]",
            str(output_file),
        ]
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
    # FFmpeg использует один переход, ограниченный самым коротким треком.
    actual_crossfade = min(crossfade_sec, min(durations) / 2)
    for f, duration in zip(input_files, durations):
        end_time = current_time + duration
        timestamps.append(
            {
                "track": f.name,
                "start": round(current_time, 1),
                "end": round(end_time, 1),
            }
        )

        # Для следующего трека отнимаем время перехода
        current_time = end_time - actual_crossfade

    if use_smart and len(input_files) > 1:
        success = _merge_with_pycrossfade(input_files, output_file, crossfade_sec)
        if success:
            return timestamps

    _merge_with_ffmpeg_fallback(input_files, output_file, actual_crossfade)
    return timestamps

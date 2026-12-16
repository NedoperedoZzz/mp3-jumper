from pathlib import Path

from mutagen import File


def extract_metadata(file_path: Path, fallback_title: str = "") -> dict:
    """Читает теги MP3/M4A и использует имя трека, если названия нет."""
    try:
        audio = File(file_path, easy=True) or {}
    except Exception:
        audio = {}
    return {
        "artist": (audio.get("artist") or [""])[0],
        "title": (audio.get("title") or [fallback_title or file_path.stem])[0],
    }


def format_prompt_metadata(metadata_list: list[dict]) -> str:
    """Формирует компактный промпт для LLM (без лишних токенов)."""
    tracks = []
    for tags in metadata_list[:20]:
        fields = (tags["artist"], tags["title"])
        tracks.append(" — ".join(" ".join(s.split())[:96] for s in fields if s))
    return "Список треков для микса:\n" + "\n".join(tracks)

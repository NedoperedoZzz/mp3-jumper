import json
import os
import shutil
import subprocess
import time
import uuid
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import BoundedSemaphore

from fastapi import FastAPI, File, Form, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.audio import InvalidTrack, merge_audio
from app.llm import LLMUnavailable, generate_mix_title, llm_status
from app.metadata import extract_metadata, format_prompt_metadata

app = FastAPI()
title_slot = BoundedSemaphore(1)
TEMP_DIR = Path("temp/mixes")
TEMP_DIR.mkdir(parents=True, exist_ok=True)

# Фронтенд может лежать на GitHub Pages, а этот API — на Render/Fly/VPS.
# Тогда браузер идёт сюда с другого origin, и без CORS он получит отказ.
# По умолчанию CORS выключен (тот же источник), список включается переменной:
#   ALLOWED_ORIGINS="https://nedoperedozzz.github.io,http://127.0.0.1:8000"
ALLOWED_ORIGINS = [
    o.strip() for o in os.getenv("ALLOWED_ORIGINS", "").split(",") if o.strip()
]
if ALLOWED_ORIGINS:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=ALLOWED_ORIGINS,
        allow_methods=["GET", "POST"],
        allow_headers=["*"],
    )


@app.get("/favicon.ico", include_in_schema=False)
async def favicon():
    return FileResponse("static/favicon.ico")


@app.get("/style.css", include_in_schema=False)
def stylesheet():
    return FileResponse("static/style.css")


@app.get("/api/health")
def health():
    """Проверка живости для фронтенда: работает ли склейка и настроена ли модель."""
    ffmpeg = bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))
    return {
        "status": "ok",
        "ffmpeg": ffmpeg,
        "smart": ffmpeg,
        "cors_enabled": bool(ALLOWED_ORIGINS),
        "llm": llm_status(),
    }


@app.post("/api/merge")
def merge_files(files: list[UploadFile] = File(...), use_smart: str = Form("false")):
    if any(not (f.filename or "").lower().endswith((".mp3", ".m4a")) for f in files):
        return JSONResponse(status_code=400, content={"error": "Выберите MP3 или M4A."})

    # На Render нет постоянного диска. Убираем старые результаты при новой склейке.
    cutoff = time.time() - 3600
    for mix in TEMP_DIR.glob("*/mix.mp3"):
        try:
            if mix.stat().st_mtime < cutoff:
                shutil.rmtree(mix.parent)
        except OSError:
            continue

    session_id = str(uuid.uuid4())
    with TemporaryDirectory(dir=TEMP_DIR.parent) as tmp:
        work = Path(tmp)
        result = work / "result"
        result.mkdir()
        paths = []
        metadata = []
        for i, upload in enumerate(files):
            # Имена на диске не зависят от клиента, даже для одноимённых треков.
            path = work / f"{i}.mp3"
            with path.open("wb") as buffer:
                shutil.copyfileobj(upload.file, buffer)
            paths.append(path)
            label = Path(upload.filename.replace("\\", "/")).stem
            metadata.append(extract_metadata(path, label))

        try:
            times = merge_audio(
                paths, result / "mix.mp3", use_smart=use_smart.lower() == "true"
            )
        except InvalidTrack as exc:
            return JSONResponse(status_code=400, content={"error": str(exc)})
        except subprocess.CalledProcessError as exc:
            if exc.returncode < 0:
                return JSONResponse(
                    status_code=503,
                    content={"error": "Сервер прервал обработку. Повторите позже."},
                )
            return JSONResponse(
                status_code=422,
                content={"error": "FFmpeg не смог объединить звуковые дорожки."},
            )
        for item, upload in zip(times, files):
            item["track"] = Path(upload.filename).name
        (result / "timestamps.json").write_text(
            json.dumps(times, ensure_ascii=False), encoding="utf-8"
        )
        (result / "meta.txt").write_text(
            format_prompt_metadata(metadata), encoding="utf-8"
        )
        result.rename(TEMP_DIR / session_id)
    return {"session_id": session_id, "status": "success"}


@app.post("/api/generate-title")
def generate_title(session_id: str = Form(...), temperature: float = Form(0.7)):
    try:
        session_id = str(uuid.UUID(session_id))
    except ValueError:
        return JSONResponse(status_code=404, content={"error": "Session not found"})
    meta_file = TEMP_DIR / session_id / "meta.txt"
    if not meta_file.exists():
        return JSONResponse(status_code=404, content={"error": "Session not found"})

    prompt = meta_file.read_text(encoding="utf-8")
    if not title_slot.acquire(blocking=False):
        return JSONResponse(
            status_code=429,
            content={"error": "Генерация занята. Повторите чуть позже."},
        )
    try:
        title = generate_mix_title(prompt, temperature)
    except LLMUnavailable as exc:
        # Не притворяемся успехом: фронт покажет настоящую причину
        return JSONResponse(status_code=503, content={"error": str(exc)})
    finally:
        title_slot.release()
    return {"title": title}


@app.get("/api/timestamps/{session_id}")
def get_timestamps(session_id: uuid.UUID):
    ts_path = TEMP_DIR / str(session_id) / "timestamps.json"
    if not ts_path.exists():
        return JSONResponse(status_code=404, content={"error": "Not found"})
    return FileResponse(ts_path, media_type="application/json")


@app.get("/api/download/{session_id}")
def download_mix(session_id: uuid.UUID, filename: str = "my_mix.mp3"):
    mix_path = TEMP_DIR / str(session_id) / "mix.mp3"
    if not mix_path.exists():
        return JSONResponse(status_code=404, content={"error": "Mix not found"})
    return FileResponse(
        mix_path,
        filename=filename,
        media_type="audio/mpeg",
        headers={"Accept-Ranges": "bytes"},  # <-- Добавляем поддержку перемотки
    )


# Регистрируем последним, чтобы маршруты API имели приоритет.
app.mount("/", StaticFiles(directory="frontend", html=True), name="frontend")

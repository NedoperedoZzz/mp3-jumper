# MixMaster на Render

[Основной сайт](https://mp3-jumper.onrender.com/) и [API](https://mp3-jumper.onrender.com/api/health) работают в одном Docker-контейнере.
FastAPI отдаёт HTML и JavaScript из `frontend/`, а стили и иконку из `static/`.
Браузер отправляет MP3 на `/api/merge`. FFmpeg выполняет склейку на сервере.
Отдельный API-адрес и CORS при таком запуске не нужны.

[Резервная версия на Pages](https://nedoperedozzz.github.io/mp3-jumper/) работает автономно. Её публикует `03-pages.yml` из `static/`.

## 1. Кто считает LLM

Генерация названия живёт в `app/llm.py` и вызывается **на стороне сервера**. Модель
переключается переменными окружения, код от этого не меняется:

| Режим | Переменные | Где считается | Когда выбрать |
|---|---|---|---|
| `LLM_PROVIDER=ollama` (по умолчанию) | `OLLAMA_MODEL` (qwen2.5:0.5b), `OLLAMA_HOST` | твоя машина, где запущен `ollama serve` | локальная разработка, `uvicorn` на ноутбуке |
| `LLM_PROVIDER=openai` | `LLM_BASE_URL`, `LLM_API_KEY`, `LLM_MODEL` | провайдер API | любой хостинг, включая Render/Fly free |

`openai` — это «любой OpenAI-совместимый `/chat/completions`», например:

| Провайдер | `LLM_BASE_URL` | пример `LLM_MODEL` |
|---|---|---|
| OpenRouter | `https://openrouter.ai/api/v1` | `meta-llama/llama-3.2-1b-instruct:free` |
| Groq | `https://api.groq.com/openai/v1` | `llama-3.2-1b-preview` |
| DeepSeek | `https://api.deepseek.com/v1` | `deepseek-chat` |

Для GigaChat задайте `LLM_PROVIDER=gigachat`, `GIGACHAT_AUTH_KEY` и при необходимости `GIGACHAT_MODEL`.
Добавляйте секреты только в **Environment** в панели Render.
При выборе облачной модели для генерации названия сервер отправляет провайдеру метаданные треков.

На Render выбран `LLM_PROVIDER=openai`. Пока не заданы адрес API, ключ и модель, `/api/health` сообщает `llm.configured=false`, а кнопка генерации скрыта. Склейка доступна независимо от модели.
Если настроенная модель не отвечает, `POST /api/generate-title` возвращает HTTP 503.

## 2. Обновление и запуск на Render

Сервис подключён через **Public Git Repository** к ветке `master`.
После отправки изменений на GitHub дождитесь успешной проверки Quality CI.
В панели Render откройте **mp3-jumper → Manual Deploy → Deploy latest commit**.
После запуска проверьте хеш коммита, статус **Live** и [ответ API](https://mp3-jumper.onrender.com/api/health).

Для отдельной установки используйте [render.yaml](../render.yaml) или создайте Web Service со следующими параметрами.

| Параметр | Значение |
|---|---|
| Runtime | Docker |
| Dockerfile Path | `./my_container.dockerfile` |
| Root Directory | Корень репозитория |
| Health Check Path | `/api/health` |
| Регион и тариф | Frankfurt, Free |

Переменные окружения, которые читает приложение:

| Переменная | Назначение | По умолчанию |
|---|---|---|
| `ALLOWED_ORIGINS` | список origin'ов через запятую, которым разрешён CORS | пусто = CORS выключен |
| `LLM_PROVIDER` | `ollama`, `openai` или `gigachat` | `ollama` |
| `LLM_BASE_URL` / `LLM_API_KEY` / `LLM_MODEL` | облачный режим | — |
| `LLM_TIMEOUT` | секунды на запрос к модели | `60` |
| `OLLAMA_MODEL` | имя модели в Ollama | `qwen2.5:0.5b` |
| `PORT` | порт uvicorn (ставит хостинг) | `10000` в Docker |

### Ограничения бесплатного тарифа

- После [15 минут простоя](https://render.com/docs/free) сервис засыпает. Запуск может занять около минуты.
- Входные файлы удаляются после склейки. При следующей склейке сервер очищает каталоги результатов старше часа. Временный диск также сбрасывается при перезапуске.
- В образе есть FFmpeg и ffprobe. Библиотека pyCrossfade не входит в зависимости. Интерфейс показывает анализ BPM только при `smart=true` в ответе API.

## 3. Альтернатива: Fly.io

```bash
fly launch --dockerfile my_container.dockerfile --no-deploy
fly secrets set LLM_PROVIDER=openai LLM_BASE_URL=https://openrouter.ai/api/v1 \
                LLM_MODEL=meta-llama/llama-3.2-1b-instruct:free LLM_API_KEY=sk-or-...
fly deploy
fly ips allocate-v6   # если нужен IPv6
```

Задайте в `fly.toml` значение `internal_port`, совпадающее с `PORT` в контейнере.

## 4. Проверка после деплоя

Подготовьте два тестовых MP3 без личных данных. Команда склейки загрузит их на сервер.

```bash
BASE=https://mp3-jumper.onrender.com
curl -fsS "$BASE/api/health"
curl -fsS "$BASE/api/merge" -F "files=@test1.mp3" -F "files=@test2.mp3"
```

В первом ответе ожидаются `status: ok` и `ffmpeg: true`, во втором — `session_id`.
Подставьте полученный идентификатор в `/api/timestamps/{session_id}` и `/api/download/{session_id}`, чтобы проверить тайм-коды и получить MP3.

## 5. Тесты

`tests/test_llm.py` и `tests/test_api_llm.py` покрывают оба провайдера, отсутствие
конфигурации, HTTP-ошибку провайдера и то, что 503 возвращается вместо маскирующего
fallback'а. `pytest tests/ -q` прогоняет всё без сети (транспорт замокан).

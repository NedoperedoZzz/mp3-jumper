# MixMaster на Render

[Основной сайт](https://mp3-jumper.onrender.com/) и [API](https://mp3-jumper.onrender.com/api/health) работают в одном Docker-контейнере.
FastAPI отдаёт HTML и JavaScript из `frontend/`, а стили и иконку из `static/`.
Браузер отправляет MP3 и M4A на `/api/merge`. FFmpeg выполняет склейку на сервере.
Отдельный API-адрес и CORS при таком запуске не нужны.

[Резервная версия на Pages](https://nedoperedozzz.github.io/mp3-jumper/) работает автономно. Её публикует `03-pages.yml` из `static/`.

## 1. Названия миксов

Генерация названия живёт в `app/llm.py` и вызывается **на стороне сервера**. Модель
переключается переменными окружения, код от этого не меняется:

| Режим | Переменные | Где считается | Когда выбрать |
|---|---|---|---|
| `LLM_PROVIDER=gigachat` | `GIGACHAT_AUTH_KEY`, `GIGACHAT_MODEL`, `GIGACHAT_SCOPE` | GigaChat API | Render |
| `LLM_PROVIDER=ollama` (по умолчанию) | `OLLAMA_MODEL` (qwen2.5:0.5b), `OLLAMA_HOST` | твоя машина, где запущен `ollama serve` | локальная разработка, `uvicorn` на ноутбуке |
| `LLM_PROVIDER=openai` | `LLM_BASE_URL`, `LLM_API_KEY`, `LLM_MODEL` | провайдер API | любой хостинг, включая Render/Fly free |

`openai` — это «любой OpenAI-совместимый `/chat/completions`», например:

| Провайдер | `LLM_BASE_URL` | пример `LLM_MODEL` |
|---|---|---|
| OpenRouter | `https://openrouter.ai/api/v1` | `meta-llama/llama-3.2-1b-instruct:free` |
| Groq | `https://api.groq.com/openai/v1` | `llama-3.2-1b-preview` |
| DeepSeek | `https://api.deepseek.com/v1` | `deepseek-chat` |

### GigaChat 3 Ultra

В Render откройте **Environment** и задайте `LLM_PROVIDER=gigachat`. В переменную `GIGACHAT_AUTH_KEY` вставьте ключ авторизации из личного кабинета GigaChat. Оставьте ключ только на сервере. По умолчанию используются `GIGACHAT_MODEL=GigaChat-3-Ultra` и `GIGACHAT_SCOPE=GIGACHAT_API_PERS`.

Сервер получает токен по [схеме авторизации Сбера](https://developers.sber.ru/docs/ru/gigachat/api/reference/rest/gigachat-api) и обращается к [Ultra](https://developers.sber.ru/docs/ru/gigachat/models/gigachat-3-ultra) через `https://api.giga.chat/v1/chat/completions`. Для проверки HTTPS только в клиент GigaChat добавлен [открытый корневой сертификат НУЦ](https://gu-st.ru/content/lending/russian_trusted_root_ca_pem.crt) из [инструкции провайдера](https://developers.sber.ru/docs/ru/gigachat/certificates). При необходимости укажите свой пакет CA в `GIGACHAT_CA_BUNDLE`.

`llm.configured` в `/api/health` показывает наличие конфигурации. Доступ к модели проверяется при генерации. Кнопка доступна всем посетителям сайта после склейки и расходует квоту владельца ключа. Запрос отправляется по нажатию. Сервер передаёт до 20 пар «исполнитель — название», используя имя файла при отсутствии названия. Загруженные треки модели не передаются. Сервер обрабатывает один запрос генерации за раз.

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
- В режиме `use_smart=true` FFmpeg читает до 12 секунд с каждой стороны стыка. По паузам и ритму выбирается длительность перекрытия. Если темп определить не удалось, применяется плавный переход до 4,5 секунды. Сильное расхождение темпов сокращает его до 2 секунд. У коротких треков переход ограничен половиной длительности.
- В `/api/timestamps/{session_id}` поле `overlap` задаёт секунды перекрытия со следующим треком, `aligned` показывает, применялось ли совмещение по ритму.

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

Запустите `pytest tests/ -q`. Тесты обращаются к локальному FFmpeg и имитируют ответы провайдеров моделей. Для запуска ключи не требуются.

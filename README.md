# Homestream

Личный стриминговый сервис «как Spotify», но из своей коллекции аудиофайлов.

## Концепция
- Сервер сканирует заданную папку с музыкой, строит библиотеку (метаданные, обложки).
- Мультипользовательский: общая библиотека, личные плейлисты.
- Клиенты: **Svelte SPA**, **Tauri desktop**, **нативный Android (Kotlin + Media3)**.
- Стриминг: lossless-оригинал + адаптивная HLS-лестница 96/160/320 kbps AAC с ленивым транскодом и LRU-кэшем (FFmpeg).

## Статус
🚧 M2 (стриминг) готов — lossless-оригинал с Range-запросами, HLS-лестница 96/160/320 kbps с ленивым транскодом ffmpeg и LRU-кэшем на диске, обложки из встроенных тегов/сайдкаров, JWT также через `?token=*** для `<audio>`/hls.js.
M1 (server core): скан библиотеки, SQLite, REST API, JWT-auth, роли, личные плейлисты, загрузка музыки админом.
См. вехи в [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) §5 и [docs/TZ-draft.md](docs/TZ-draft.md).

## Стек
- Backend: **Python 3.12, FastAPI + SQLAlchemy 2.0 + SQLite** (aiosqlite для async-доступа нет — синхронные сессии в threadpool), FFmpeg (для M2: HLS/транскод)
- Auth: JWT (HS256, `pyjwt`), argon2-хэши паролей
- Metadata: mutagen
- Деплой: Docker (python:3.12-slim + ffmpeg), `docker-compose.yml`
- Web: Svelte (M3), Desktop: Tauri (M4), Android: Kotlin + Media3 (M4)

## Запуск сервера (dev)
```bash
cd server
python -m venv .venv && .venv/bin/pip install -r requirements.txt
export HS_MUSIC_DIR=/path/to/music HS_DATA_DIR=./data
export HS_ADMIN_USER=admin HS_ADMIN_PASSWORD=*** secret>
.venv/bin/python -m uvicorn app.main:app --port 8000
```
CLI: `python -m app.cli init-db | create-user USER PASS [--role user|admin] | rescan`

## Запуск через Docker
```bash
HS_MUSIC_DIR=/path/to/music HS_ADMIN_PASSWORD=*** docker compose up -d
```
Тома: `music/` (коллекция), `data/` (SQLite, кэш HLS, обложки). Env: `HS_MUSIC_DIR`, `HS_DATA_DIR`, `HS_SECRET_KEY`, `HS_ADMIN_USER`, `HS_ADMIN_PASSWORD` (см. [.env.example](.env.example)).

## Тесты
```bash
cd server && pytest tests/ -q
```
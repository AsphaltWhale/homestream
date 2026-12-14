# Архитектура Homestream (v0.1 draft)

## Решения (приняты 2026-12-14)
| Вопрос | Решение |
|---|---|
| Коллекция | 100–500 ГБ, FLAC + смешанные форматы |
| Сервер | домашний сервер / NAS / Linux-машинка |
| Транскодинг | адаптивный HLS с лестницей дорожек + дисковый кэш |
| Пользователи | несколько аккаунтов (я + семья/друзья), общая библиотека |
| Клиенты | Web SPA + Tauri (desktop) + нативный Kotlin (Android) |

## 1. Общая схема

```
[Web SPA] [Tauri desktop] [Android/Kotlin]
      \        |              /
       --- HTTPS (REST + HLS) ---
                |
        [FastAPI server]
          /     |      \
   [SQLite] [FFmpeg] [Кэш HLS]
                |
        [Папка с музыкой]
```

## 2. Сервер

### 2.1 Стек
- **Python 3.12 + FastAPI** (async-стриминг, familiar stack — как в task_tracker).
- **FFmpeg** — транскодирование.
- **SQLite** (WAL) — метаданные, плейлисты, пользователи. Для 100–500 ГБ и нескольких пользователей более чем достаточно; Postgres — только если позже появится кластер.
- **mutagen** — чтение тегов/обложек; **watchfiles** — инкрементальный rescan.

### 2.2 Библиотека
- Скан рекурсивный, инкрементальный по_mtime/размеру + ночной full-rescan.
- Сущности: `Track`, `Album`, `Artist`, `Playlist` (личные), `User`, `PlayHistory`, `Rating`.
- Библиотека **общая** для всех пользователей; плейлисты, оценки, история — **личные**.
- Обложки: из тегов, кэш в `_covers/` (размеры 96/256/512).

### 2.3 Стриминг: адаптивный HLS + лестница
Лестница качества (на трек, если исходник сжатее — не апскейним):
- `L0 low` — AAC 96 kbps (мобильный интернет)
- `L1 medium` — AAC 160 kbps
- `L2 high` — AAC 320 kbps
- `L3 lossless` — оригинал (FLAC/ALAC отдаётся как есть, прогрессив-стрим с range-запросами; FLAC играет в браузерах и ExoPlayer)

Поведение:
- Клиент шлёт выбранный уровень (`auto` / конкретный).
- Для HLS-дорожек: сервер транскодирует **лениво** — сегменты нужной дорожки генерируются по запросу и кладутся в дисковый кэш `cache/hls/<track>/<rung>/`.
- Кэш: LRU с лимитом (напр. 50 ГБ), фоновая очистка.
- `auto` = клиент сам переключается между плейлистами `.m3u8` разных дорожек по измеряемой скорости (или сервер отдаёт master-plylist с 3 дорожками; решение за клиентом — ExoPlayer/hls.js умеют оба).
- Для lossless: прокси-стрим оригинала с HTTP Range (без транскода, нулевая нагрузка CPU).

### 2.4 API (REST, JSON)
- `POST /api/auth/login` → JWT (access + refresh), argon2-хэш паролей.
- `GET /api/browse` — альбомы/исполнители/все треки, поиск, сортировка.
- `GET /api/tracks/{id}/stream?quality=auto|low|medium|high|lossless` → master `.m3u8` или прокси-стрим.
- `GET /api/playlists` CRUD (личные), `POST /api/rating`, `GET /api/history`.
- Admin: управление пользователями, статус скана, статистика кэша.

### 2.5 Безопасность
- Все пароли — argon2id; JWT с коротким access-ttl.
- Доступ снаружи: ❓ undecided — Tailscale (рекомендуется) / публичный HTTPS / только LAN.

## 3. Клиенты

### 3.1 Web (SPA)
- **Svelte + Vite** (лёгкий бандл, идеален для плеера) или vanilla TS — уточнить.
- hls.js для HLS, `<audio>` для lossless-оригинала.
- Фичи v1: очередь, поиск, плейлисты,quality-селектор с явным показанием трафика (~МБ/трек), обложки, resume-playback.

### 3.2 Desktop — Tauri v2
- Обёртка над тем же SPA (один код базы — веб-плеер), Rust-shell даёт трей, горячие клавиши, автозапуск.
- ❓ офлайн-кэш треков — later phase.

### 3.3 Android — нативный Kotlin
- **Media3 / ExoPlayer** (нативный HLS, background-play, notification-контроллер, lockscreen).
- Compose UI, тот же REST API.
- ❓ скачивание для офлайна — later phase (кандидат: да, v2).

## 4. Монорепозиторий
```
homestream/
├── server/      # FastAPI + FFmpeg
├── web/         # Svelte SPA
├── desktop/     # Tauri
├── android/     # Kotlin/Compose
└── docs/
```

## 5. Этапы
- **M0** — проектирование (текущий) ✅
- **M1** — server core: скан, SQLite, REST, auth
- **M2** — стриминг: оригинал + HLS-лестница + кэш
- **M3** — web-плеер v1
- **M4** — Tauri desktop
- **M5** — Android v1
- **M6** — полировка: офлайн, remote access, статистика
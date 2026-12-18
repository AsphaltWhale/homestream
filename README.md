# Homestream

[![CI](https://github.com/AsphaltWhale/homestream/actions/workflows/ci.yml/badge.svg)](https://github.com/AsphaltWhale/homestream/actions/workflows/ci.yml)
[![Release v0.4.1](https://img.shields.io/badge/release-v0.4.1-blue)](https://github.com/AsphaltWhale/homestream/releases/tag/v0.4.1)

Личный стриминговый сервис «как Spotify», но из своей коллекции аудиофайлов.

## Готовые сборки (v0.4.1)
- 🐳 **Сервер (Docker):** `docker pull ghcr.io/asphaltwhale/homestream-server:v0.4.1` — или tar.gz-архив в релизе
- 🪟 **Windows:** `Homestream_0.4.1_x64-setup.exe` (NSIS, x64)
- 📱 **Android:** `homestream-v0.1.0-android-debug.apk` (minSdk 26, debug-подпись)

Все артефакты: [релиз v0.4.1](https://github.com/AsphaltWhale/homestream/releases/tag/v0.4.1)

## Концепция
- Сервер сканирует заданную папку с музыкой, строит библиотеку (метаданные, обложки).
- Мультипользовательский: общая библиотека, личные плейлисты.
- Клиенты: **Svelte SPA**, **Tauri desktop**, **нативный Android (Kotlin + Media3)**.
- Стриминг: lossless-оригинал + адаптивная HLS-лестница 96/160/320 kbps AAC с ленивым транскодом и LRU-кэшем (FFmpeg).

## Статус
✅ M8 (обновления): сервер проверяет GitHub Releases на новую версию (`GET /api/admin/updates`, кэш на сутки, `HS_UPDATE_CHECK=0` отключает) и показывает админу баннер «доступна версия X»; Windows-трей умеет «Проверить обновления…» — сам скачает новый установщик из релиза и запустит его (установщик при обновлении сохраняет службу/данные и получает папку музыки из трея заранее). Подробности — в секции «Обновления» ниже.
✅ M7 (метаданные): после скана библиотеки сервер автоматически ищет необогащённые альбомы и переписывает отображаемые поля в БД — названия треков, номера треков/дисков, название альбома, год, кредиты исполнителей. Аудиофайлы не изменяются никогда. Для админа — кнопка «Обновить метаданные» с окном выбора кандидата на странице альбома. **Основной источник — Deezer** (публичное API, доступен из любой сети, отдаёт жанры альбомов); канонический MusicBrainz переключается через `HS_METADATA_PROVIDER=musicbrainz`. Подробности — в секции «Метаданные» ниже.
✅ M6 (деплой и полировка): **статистика прослушивания** — сервер пишет каждый старт стрима (дедупликация повторов), API `/api/history`, `/api/stats/summary`, `/api/stats/top`, в SPA — страница «Статистика» (`#/stats`) с карточками, графиком по дням, топами и историей. **CI** — `.github/workflows/ci.yml` (pytest + сборка web; запустится после пуша на GitHub). **HTTPS/firewall** — руководство [docs/DEPLOY.md](docs/DEPLOY.md) (Caddy + Let's Encrypt / внутренняя CA для IP / правила ufw, firewalld, Windows).
✅ M5 (Android v1): нативный клиент Kotlin + Compose + Media3 готов и **проверен на живом устройстве** (Redmi, Android 14): логин, библиотека, воспроизведение оригинала/HLS, фоновое воспроизведение с медиа-уведомлением — end-to-end против локального сервера.
✅ M4 (Tauri desktop): обёртка над SPA — страница подключения к серверу (адрес проверяется через `/api/health` и сохраняется), системный трей (закрытие окна скрывает его в трей), автозапуск при входе, глобальные хоткеи (медиа-клавиши + Ctrl+Alt+P/←/→), уведомление о завершении сканирования библиотеки.
✅ M3 (web-плеер v1) готов — Svelte SPA: треки/альбомы/исполнители/плейлисты, поиск, очередь, плеер с выбором качества (lossless / HLS 96–320), обложки, продолжение с места остановки, управление плейлистами, загрузка треков. Собранная SPA раздаётся самим сервером.
✅ M2 (стриминг): lossless-оригинал с Range-запросами, HLS-лестница 96/160/320 kbps с ленивым транскодом ffmpeg и LRU-кэшем на диске, обложки из встроенных тегов/сайдкаров, JWT также передаётся query-параметром `token` для <audio>/hls.js.
✅ M1 (server core): скан библиотеки, SQLite, REST API, JWT-auth, роли, личные плейлисты, загрузка музыки админом.
✅ M3.1 (полировка веб-плеера): персистентность очереди между перезагрузками страницы, горячие клавиши + Media Session API, адаптивная вёрстка ≤760px, автопродление JWT.
См. вехи в [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) §5 и [docs/TZ-draft.md](docs/TZ-draft.md). Деплой — HTTPS и firewall: [docs/DEPLOY.md](docs/DEPLOY.md).

## Скриншоты

**Треки — десктоп** (список, сайдбар, плеер-бар с воспроизведением)
![Треки — десктоп](docs/screenshots/01-tracks-desktop.png)

**Альбомы — десктоп** (сетка альбомов с обложками)
![Альбомы — десктоп](docs/screenshots/02-albums-desktop.png)

**Страница альбома** (треклист альбома, кнопка «Играть альбом»)
![Страница альбома](docs/screenshots/04-album-page.png)

**Мобильная вёрстка ≤760px** (сайдбар-иконки, компактный плеер)
![Мобильная вёрстка](docs/screenshots/03-mobile.png)

## Стек
- Backend: **Python 3.12, FastAPI + SQLAlchemy 2.0 + SQLite** (aiosqlite для async-доступа нет — синхронные сессии в threadpool), FFmpeg (для M2: HLS/транскод)
- Auth: JWT (HS256, `pyjwt`), argon2-хэши паролей
- Metadata: mutagen
- Деплой: Docker (python:3.12-slim + ffmpeg), `docker-compose.yml`
- Web: Svelte (M3), Desktop: Tauri v2 (M4), Android: Kotlin + Media3 (M5)

## Запуск сервера (dev)
```bash
cd server
python -m venv .venv && .venv/bin/pip install -r requirements.txt
export HS_MUSIC_DIR=/path/to/music HS_DATA_DIR=./data
export HS_ADMIN_USER=admin HS_ADMIN_PASSWORD=<secret>
.venv/bin/python -m uvicorn app.main:app --port 8000
```
CLI: `python -m app.cli init-db | create-user USER PASS [--role user|admin] | reset-password USER PASS | rescan`

## Запуск через Docker
Готовый образ (собирается CI по тегу, лежит также архивом в [релизах](https://github.com/AsphaltWhale/homestream/releases)):
```bash
docker pull ghcr.io/asphaltwhale/homestream-server:v0.4.1
docker run -d --name homestream -p 8000:8000 \
  -v /path/to/music:/music -v /path/to/data:/data \
  -e HS_ADMIN_PASSWORD=<password> \
  ghcr.io/asphaltwhale/homestream-server:v0.4.1
```
Или из исходников через compose:
```bash
HS_MUSIC_DIR=/path/to/music HS_ADMIN_PASSWORD=<password> docker compose up -d
```
Тома: `music/` (коллекция), `data/` (SQLite, кэш HLS, обложки). Env: `HS_MUSIC_DIR`, `HS_DATA_DIR`, `HS_SECRET_KEY`, `HS_ADMIN_USER`, `HS_ADMIN_PASSWORD` (см. [.env.example](.env.example)).

## Windows-сервер (установщик)

NSIS-установщик (`windows/installer.nsi`) ставит сервер как службу Windows — без Python и ручной настройки:

- мастер спрашивает папку с музыкой (с валидацией пути) и логин/пароль администратора;
- конфиг и данные живут в `%ProgramData%\Homestream` — служба под LocalSystem не видит `%LOCALAPPDATA%`, а конфиг переживает обновления;
- служба `HomestreamServer` (обёртка WinSW) + трей-иконка: статус службы, открытие веб-UI, перезапуск, остановка;
- автообновление (M8): в трей-меню «Проверить обновления…» — сервер проверяет GitHub Releases, при новой версии установщик скачивается и запускается сам (конфиг, библиотека и папка музыки сохраняются);
- восстановление пароля: `HomestreamServer.exe reset-password <user> <password>`;
- тихая установка `/S` намеренно не поддерживается: без UI нельзя передать папку музыки, установщик прерывается (страхующий guard в секции).

Сборка из исходников (одной командой):
```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File windows\build.ps1
```
Конвейер: тесты → сборка SPA → PyInstaller exe → укладка dist (иконка, web, WinSW, ffmpeg) → NSIS-установщик → `build\homestream-server-<версия>-x64-setup.exe`.
Требования: `server\.venv` с зависимостями + pyinstaller, node/npm, NSIS 3.x; WinSW и ffmpeg скачиваются один раз и кэшируются в `%TEMP%`.

## Тесты
```bash
cd server && pytest tests/ -q
```

## Веб-клиент (M3)
```bash
cd web
npm install
npm run build   # сборка в web/dist — сервер раздаёт её автоматически (StaticFiles на "/")
# либо dev-режим с hot-reload (Vite на :5173, /api проксируется на :8000):
npm run dev
```
SPA использует hash-роутинг (`#/tracks`, `#/album/:id`, `#/playlist/:id`, …) и работает под mount-ом StaticFiles без server-side fallback. JWT хранится в localStorage и подставляется в запросы <audio>/hls.js query-параметром `token`.

## Desktop-клиент (M4)
Обёртка над той же SPA на Tauri v2 (`desktop/`). При первом запуске показывается локальная страница подключения: адрес сервера проверяется (`GET /api/health`), сохраняется в конфиг приложения, и окно переходит на сервер; при последующих запусках SPA открывается сразу. Схему можно не указывать — по умолчанию `http://`.

- **Системный трей**: закрытие окна скрывает его в трей; в меню — «Открыть Homestream», «Воспроизведение / пауза», «Запускать при входе» (автозапуск), «Изменить сервер…», «Выход».
- **Глобальные хоткеи**: медиа-клавиши (▶/⏸, ⏮, ⏭) + `Ctrl+Alt+P` / `Ctrl+Alt+←` / `Ctrl+Alt+→` как запасной вариант; действия доставляются в страницу и работают даже без фокуса окна.
- **Уведомления**: десктопное уведомление, когда сервер завершает сканирование библиотеки (клиент опрашивает `scan-status`).

```bash
cd desktop
npm install       # @tauri-apps/cli
npm run dev       # dev-окно (Rust-сторона пересобирается при изменениях)
npm run build     # NSIS-установщик: desktop/src-tauri/target/release/bundle/nsis/
# или bash desktop/build-installer.sh — то же, но в один джоб (CARGO_BUILD_JOBS=1):
# безопасно при нехватке памяти (иначе параллельная компиляция может упасть с LNK1102)
```
Windows: нужен WebView2 (в Win10/11 обычно уже есть; установщик скачает bootstrapper). Rust: stable + MSVC (Windows) / webkit2gtk (Linux) / Xcode CLT (macOS).

## Android-клиент (M5)

Нативный клиент в `android/`: Kotlin, Jetpack Compose (Material 3), Media3 (ExoPlayer) + MediaSessionService.

- **Логин** с сохранением JWT в SharedPreferences; повторный вход не нужен, пока токен жив.
- **Библиотека**: треки/альбомы/исполнители/плейлисты, поиск, нижняя навигация; обложки из API.
- **Плеер**: lossless-оригинал (HTTP Range) или HLS-лестница 96/160/320 с выбором качества на экране Now Playing; очередь, перемотка ±5 с, продолжение с места остановки.
- **Фоновое воспроизведение**: MediaSessionService + медиа-уведомление с управлением (play/pause, next/prev), MiniPlayerBar в приложении.

```bash
cd android
# нужен JDK 17 и Android SDK (platform 35, build-tools 35.0.0); путь к SDK — в android/local.properties
./gradlew :app:assembleDebug   # APK: android/app/build/outputs/apk/debug/app-debug.apk
./gradlew :app:installDebug    # установка на подключённое устройство/эмулятор
```

## Статистика прослушивания (M6)
Сервер учитывает каждый старт стрима (оригинал или HLS-мастер) в таблице `play_history`: кто, какой трек, когда, откуда (`source`: original/hls) и с какого клиента (`client`: web/desktop/android — по User-Agent). Повторные запросы одного трека в окне `HS_PLAY_DEDUP_S` секунд (по умолчанию 600) не засчитываются дважды, чтобы seek/буферизация не накручивали статистику.

API (JWT, данные только своего пользователя):
- `GET /api/history?limit&offset&days` — история прослушивания (пагинация);
- `GET /api/stats/summary?days` — всего прослушиваний, время, уникальные треки/исполнители + разбивка по дням;
- `GET /api/stats/top?kind=tracks|artists|albums&limit&days` — топы.

В SPA — страница «Статистика» (`#/stats`): карточки-сводка, график активности по дням, топы треков/исполнителей/альбомов (с кнопкой «Играть топ») и недавняя история с метками источника/клиента.

## Метаданные: Deezer и MusicBrainz (M7)

После скана библиотеки сервер автоматически находит в источнике метаданных альбомы, ещё не обогащённые, и переписывает в базе данных отображаемые поля: названия треков, номера треков и дисков, название альбома, год и кредиты исполнителей — вместо имён файлов. **Аудиофайлы не изменяются никогда**: если файл изменится на диске, сканер ресинхронизирует трек из тегов, а альбом можно идентифицировать заново.

- **Источник метаданных** задаётся `HS_METADATA_PROVIDER`: `deezer` (по умолчанию — публичное API, доступное из любой сети, плюс жанры альбомов) или `musicbrainz` (канонический источник — для сетей, где он доступен). Оба провайдера дают одинаковую форму кандидатов, поэтому поиск, ранжирование и применение общие; в БД запоминается, какой источник дал текущие названия (`metadata_provider`);
- Автопрогон запускается фоновым потоком после скана, изменившего библиотеку (`HS_METADATA_AUTO`, по умолчанию `true`); запросы троттлятся (MusicBrainz ~1/сек, Deezer ~2/сек), с описательным User-Agent и ретраями на 429/503; для MusicBrainz можно указать зеркало через `HS_METADATA_BASE_URL`;
- Альбомы без уверенного совпадения помечаются (`enriched_at`) и не переопрашиваются на каждом скане;
- На странице альбома у админа — кнопка «🏷 Обновить метаданные»: поиск кандидатов с процентом совпадения и применение выбранного; применённые альбомы получают метку «MB ✓» / «Deezer ✓»;
- API (только админ): `GET /api/library/metadata/status` (статус фонового прогона), `POST /api/library/metadata/run` (запустить немедленно), `POST /api/library/albums/{id}/identify` (кандидаты, read-only), `POST /api/library/albums/{id}/apply-metadata` (применить кандидата: `{provider, id, title, artist}`; `provider` не указан — берётся основной источник, Deezer; старый формат `{mb_release_group_id}` также принимается).

Тесты герметичны: оба провайдера мокируются (`server/tests/test_metadata.py`, `server/tests/test_metadata_deezer.py`), в тестах `HS_METADATA_AUTO=false`.

## Умные плейлисты и радио (M7)

Второй этап M7 — автоматические подборки поверх библиотеки и истории прослушивания. Ничего не хранится: всё считается на запрос, поэтому нечему рассинхронизироваться.

**Жанры.** Сканер читает тег жанра из файлов (ID3 `TCON`/ID3v1, Vorbis `genre`, MP4 `©gen`), колонка `tracks.genre` добавляется guard-миграцией. Deezer при применении метаданных дополнительно заполняет пустые жанры треков из жанров альбома — так «по жанру» и радио работают даже на библиотеке без тегов.

API (JWT, `/api/smart`):
- `GET /api/smart/genres` — жанры библиотеки со счётчиками (регистронезависимо);
- `GET /api/smart/decades` — десятилетия альбомов со счётчиками;
- `GET /api/smart/tracks?kind=recent|frequent|new|random|genre|decade&...` — умная выборка: `recent`/`frequent` — из истории текущего пользователя (`days` — окно для `frequent`), `genre`/`decade` — по параметрам `genre`/`decade`, `new` — недавно добавленные, `random` — случайная порция;
- `GET /api/smart/radio?artist_id|album_id|track_id&limit` — радио вокруг «затравки»: сначала сам трек, затем остальной альбом, затем исполнитель, затем тот же жанр, затем случайное; порядок внутри групп тасуется, дубликаты исключаются.

В SPA: пресеты умных плейлистов на странице плейлистов, страница `#/smart/<kind>` с выбором жанра/десятилетия (`SmartView`), кнопка «📻 Радио» на страницах альбома и исполнителя и в каждой строке трека.

## Обновления (M8)

**Сервер.** `GET /api/admin/updates` (только админ, `?force=true` — мимо кэша) сверяет установленную версию с последним тегом GitHub Releases. Результат кэшируется в `data/update_check.json` на сутки, при сетевых ошибках не падает (есть свежий кэш — отвечает им). `HS_UPDATE_CHECK=0` полностью отключает исходящую проверку (air-gapped-установки). В SPA для админа — баннер «Доступна новая версия X» под шапкой; скрывается по кнопке (до следующего релиза).

**Windows.** Трей-меню «Проверить обновления…»: проверяет GitHub Releases напрямую (даже если сервер уже старой версии), сравнивает с установленной версией (`version.txt` рядом с exe, запасной путь — `DisplayVersion` в реестре) и, если есть новее: спрашивает подтверждение → качает установщик в `%TEMP%` (прогресс в тултипе трея) → запускает с UAC → трей завершается, чтобы не блокировать файлы. Установщик при обновлении останавливает старую службу, добивает процессы-удержатели exe (`taskkill`), пишет новый `version.txt`, сохраняет `%ProgramData%\Homestream` (БД + конфиг + библиотека) и получает папку музыки заранее аргументом `/MUSICDIR:"…"` от трея. Пароль админа при обновлении вводится заново — мастер этого не меняет.

**Docker/Android.** Баннер показывает актуальную версию; обновление Docker — обычный `docker pull` нового тега. Android-клиент пока без экрана обновлений (умные плейлисты — план M9, см. TO DO).

## TO DO
### M8 — обновления (завершён)
- [x] Сервер: проверка GitHub Releases с суточным кэшем, `GET /api/admin/updates`, `HS_UPDATE_CHECK`
- [x] SPA: баннер «Доступна новая версия» для админа
- [x] Windows: трей «Проверить обновления…», `version.txt` + `/MUSICDIR` + taskkill в установщике

### M9 — Android: умные плейлисты (план)
- [ ] `/api/smart/*` в Android: жанры, десятилетия, подборки («недавно/часто/новое/случайное»), радио
- [ ] Отображение жанра трека/альбома
- [ ] Пересборка APK и обновление секции «Готовые сборки»
### M7 — следующие шаги (план, не обязательства)
- [x] Метаданные: автопоиск после скана, выбор кандидатов в UI альбома, админ-API — основной источник Deezer, MusicBrainz переключается (`HS_METADATA_PROVIDER`, см. секцию выше)
- [x] Умные плейлисты / радио: автогенерация по жанру, десятилетию, «часто играемое», похожие треки — второй этап M7, только после метаданных (см. секцию выше)
- [ ] Тексты песен: встроенные теги / саидкары .lrc, отображение в web-плеере и Android
- [ ] Экспорт статистики (CSV/JSON)
- [ ] Уведомления Android о добавлении новой музыки в библиотеку
- [ ] Нормализация громкости (ReplayGain-анализ при сканировании)
- [ ] Бэкап БД и настроек (дамп + восстановление)

### M5 — Android v1 (завершён)
- [x] Нативный клиент: Kotlin + Media3 (ExoPlayer)
- [x] Библиотека, поиск, плейлисты, воспроизведение (HLS + оригинал)
- [x] Фоновое воспроизведение и медиа-уведомление
- [x] Gradle wrapper, сборка debug-APK
- [x] Тест на живом устройстве (установка, фоновое воспроизведение, медиа-уведомление) — проверено на Redmi/Android 14 против локального сервера

### M6 — деплой и полировка
- [x] HTTPS на IP: руководство `docs/DEPLOY.md` (Caddy + Let's Encrypt / внутренняя CA / firewall для ufw, firewalld, Windows)
- [x] Помощник/документация по firewall для доступа из LAN — в `docs/DEPLOY.md`
- [x] Статистика прослушивания
- [x] CI: pytest + сборка web на push — `.github/workflows/ci.yml` (запушено на GitHub, первый прогон зелёный)

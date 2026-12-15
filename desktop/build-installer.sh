#!/usr/bin/env bash
# Homestream desktop — сборка NSIS-установщика (M4).
#
# Запускать, когда на хосте достаточно свободной памяти: llama-server
# может занимать ~30 ГБ, и параллельная компиляция падает с LNK1102
# («недостаточно памяти» / «файл подкачки слишком мал»).
# Поэтому сборка ограничена одним джобом (CARGO_BUILD_JOBS=1) — медленнее,
# но стабильно.
#
# Использование: bash desktop/build-installer.sh
# Результат:    desktop/src-tauri/target/release/bundle/nsis/*.exe
set -euo pipefail

export CARGO_BUILD_JOBS=1
export CARGO_INCREMENTAL=0

cd "$(dirname "$0")"

echo "==> npm install (@tauri-apps/cli)"
npm install

echo "==> tauri build (release + NSIS)"
npm run build

echo ""
echo "==> Артефакты:"
ls -la src-tauri/target/release/bundle/nsis/ 2>/dev/null || true
find src-tauri/target/release/bundle -maxdepth 2 -type f 2>/dev/null | head -20
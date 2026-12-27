#!/usr/bin/env bash
# Быстрый перезапуск после выхода Codespace из спящего режима.
#   ./scripts/restart.sh                 -> UI + все серверы с сохранённым объёмом ОЗУ
#   ./scripts/restart.sh --ui-only       -> только Streamlit и Jupyter
#   ./scripts/restart.sh --ram 4096      -> UI + сервер с 4096 МБ ОЗУ
set -euo pipefail
cd "$(dirname "$0")/.."

if [[ "${1:-}" == "--ui-only" ]]; then
  exec python3 -m core.cli ui
fi
exec python3 -m core.cli wake --with-server "$@"

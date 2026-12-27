#!/usr/bin/env bash
# Управление туннелем playit.gg (playit-cli + playitd, x86_64):
#   ./scripts/playit.sh setup                 -> интерактивная привязка агента
#   ./scripts/playit.sh claim                 -> получить ссылку https://playit.gg/claim/...
#   ./scripts/playit.sh exchange <code>       -> завершить привязку после подтверждения
#   ./scripts/playit.sh status                -> статус демона и ссылка на дашборд
#   ./scripts/playit.sh logs                  -> последние строки лога
#   ./scripts/playit.sh import <secret_key>   -> импорт готового секрета
set -euo pipefail
cd "$(dirname "$0")/.."
exec python3 -m core.cli playit "$@"

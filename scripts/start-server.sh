#!/usr/bin/env bash
# Запуск Minecraft-сервера с выбором ОЗУ:
#   ./scripts/start-server.sh --ram 4096
#   MINECRAFT_RAM_MB=4096 ./scripts/start-server.sh
#   ./scripts/start-server.sh MyServer --ram 2048
set -euo pipefail
cd "$(dirname "$0")/.."
exec python3 -m core.cli start-server "$@"

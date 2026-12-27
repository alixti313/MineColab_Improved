#!/usr/bin/env bash
# ZIP-бэкап сервера в ./Minecraft-server/backups/
set -euo pipefail
cd "$(dirname "$0")/.."
exec python3 -m core.cli backup "$@"

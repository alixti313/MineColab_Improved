#!/usr/bin/env bash
# Корректная остановка всех запущенных серверов командой /stop.
set -euo pipefail
cd "$(dirname "$0")/.."
exec python3 -m core.cli stop-server "$@"

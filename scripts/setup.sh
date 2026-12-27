#!/usr/bin/env bash
# Повторная установка зависимостей и бинарников (после rebuild Codespace).
set -euo pipefail
cd "$(dirname "$0")/.."
bash .devcontainer/setup.sh

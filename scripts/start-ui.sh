#!/usr/bin/env bash
# Запуск Streamlit (8501) и Jupyter (8888) в фоне.
set -euo pipefail
cd "$(dirname "$0")/.."
exec python3 -m core.cli ui

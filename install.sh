#!/usr/bin/env bash
# One-time setup inside GitHub Codespaces.
set -euo pipefail
cd "$(dirname "$0")"

echo "==> [1/3] Installing system packages (Java 21, screen, curl)"
sudo apt-get update -qq
sudo apt-get install -y -qq --no-install-recommends \
  curl ca-certificates openjdk-21-jdk-headless screen >/dev/null

echo "==> [2/3] Installing playitd (release asset playit-linux-amd64 is the daemon)"
PLAYIT_VERSION="${PLAYIT_VERSION:-2.1.1}"
PLAYITD_BIN="$PWD/playitd"
if [ ! -s "$PLAYITD_BIN" ]; then
  curl -fsSL -o "$PLAYITD_BIN" \
    "https://github.com/playit-cloud/playit-agent/releases/download/v${PLAYIT_VERSION}/playit-linux-amd64"
  chmod +x "$PLAYITD_BIN"
fi
echo "    playitd binary: $PLAYITD_BIN"

echo "==> [3/3] Java version"
java -version

echo
echo "Setup complete."
echo "1) Codespaces secret SECRET_KEY must be set (already done for this repo)."
echo "2) Server starts automatically on container start via start.sh."

#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
echo "==> [1/3] Installing system packages"
sudo apt-get update -qq
sudo apt-get install -y -qq --no-install-recommends \
  curl ca-certificates screen tar python3 >/dev/null
echo "==> [2/3] Installing Temurin JDK 25"
if [ ! -x "$HOME/jdk25/bin/java" ]; then
  mkdir -p "$HOME/jdk25"
  curl -fsSL -o /tmp/jdk25.tar.gz \
    "https://api.adoptium.net/v3/binary/latest/25/ga/linux/x64/jdk/hotspot/normal/eclipse"
  tar -xzf /tmp/jdk25.tar.gz -C "$HOME/jdk25" --strip-components=1
fi
"$HOME/jdk25/bin/java" -version
echo "==> [3/3] Installing playitd"
PLAYIT_VERSION="${PLAYIT_VERSION:-2.1.1}"
PLAYITD_BIN="$PWD/playitd"
if [ ! -s "$PLAYITD_BIN" ]; then
  curl -fsSL -o "$PLAYITD_BIN" \
    "https://github.com/playit-cloud/playit-agent/releases/download/v${PLAYIT_VERSION}/playit-linux-amd64"
  chmod +x "$PLAYITD_BIN"
fi
echo "==> Setup complete"

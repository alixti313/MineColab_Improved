#!/usr/bin/env bash
# Runs the selected Minecraft core + playitd inside a GitHub Codespace.
set -euo pipefail
cd "$(dirname "$0")"

SERVER_DIR="$PWD/server"
PLAYITD_BIN="$PWD/playitd"
JAVA_BIN="${JAVA_BIN:-$HOME/jdk25/bin/java}"   # Minecraft 26.1+ needs Java 25+
RAM="${SERVER_RAM:-$(cat "$SERVER_DIR/ram.txt" 2>/dev/null || echo 4G)}"

mkdir -p "$SERVER_DIR"

# Reads core.txt / version.txt, downloads the jar if needed, ensures eula and
# server.properties (including RCON) exist. See panel.py -> "Создание сервера".
python3 panel.py --prepare

CORE="$(cat "$SERVER_DIR/core.txt" 2>/dev/null || echo purpur)"
VERSION="$(cat "$SERVER_DIR/version.txt" 2>/dev/null || echo 26.2)"
JAR="$SERVER_DIR/${CORE}-${VERSION}.jar"

if [ ! -s "$JAR" ]; then
  echo "ERROR: jar not found: $JAR" >&2
  exit 1
fi

# playit secret from Codespaces env var or gitignored local file.
if [ -n "${SECRET_KEY:-}" ]; then
  SECRET="$SECRET_KEY"
elif [ -s "$PWD/secret.txt" ]; then
  SECRET="$(tr -d '\r\n' < "$PWD/secret.txt")"
else
  echo "ERROR: no playit secret. Set Codespaces secret SECRET_KEY." >&2
  exit 1
fi

echo "==> Starting playit agent ..."
"$PLAYITD_BIN" --secret="$SECRET" --socket-path /tmp/playit.sock > "$SERVER_DIR/playit.log" 2>&1 &
PLAYIT_PID=$!

echo "==> Starting ${CORE} ${VERSION} (-Xmx${RAM}) ..."
cd "$SERVER_DIR"
"$JAVA_BIN" -Xms${RAM} -Xmx${RAM} \
  -XX:+UseG1GC -XX:+ParallelRefProcEnabled -XX:MaxGCPauseMillis=200 \
  -XX:+UnlockExperimentalVMOptions -XX:+DisableExplicitGC -XX:+AlwaysPreTouch \
  -XX:G1HeapWastePercent=5 -XX:G1MixedGCCountTarget=4 \
  -XX:InitiatingHeapOccupancyPercent=20 -XX:G1MixedGCLiveThresholdPercent=90 \
  -XX:G1RSetUpdatingPauseTimePercent=5 -XX:SurvivorRatio=32 \
  -XX:+PerfDisableSharedMem -XX:MaxTenuringThreshold=1 \
  -XX:G1NewSizePercent=30 -XX:G1MaxNewSizePercent=40 \
  -XX:G1HeapRegionSize=8M -XX:G1ReservePercent=20 \
  -jar "$JAR" nogui &
MC_PID=$!

trap 'kill "$PLAYIT_PID" "$MC_PID" 2>/dev/null || true' EXIT INT TERM
echo "    playit log : $SERVER_DIR/playit.log"
echo "    server log : $SERVER_DIR/logs/latest.log"
wait -n "$PLAYIT_PID" "$MC_PID"

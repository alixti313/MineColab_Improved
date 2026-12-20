#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
SERVER_DIR="$PWD/server"
MC_VERSION="${MC_VERSION:-26.2}"
PURPUR_BUILD="${PURPUR_BUILD:-latest}"
JAR="$SERVER_DIR/purpur-${MC_VERSION}.jar"
RAM="${SERVER_RAM:-4G}"
PLAYITD_BIN="$PWD/playitd"
JAVA_BIN="${JAVA_BIN:-$HOME/jdk25/bin/java}"
mkdir -p "$SERVER_DIR"
if [ ! -s "$JAR" ]; then
  curl -fsSL -o "$JAR" \
    "https://api.purpurmc.org/v2/purpur/${MC_VERSION}/${PURPUR_BUILD}/download"
fi
[ -f "$SERVER_DIR/eula.txt" ] || printf 'eula=true\n' > "$SERVER_DIR/eula.txt"
if [ ! -f "$SERVER_DIR/server.properties" ]; then
  cat > "$SERVER_DIR/server.properties" <<EOF
server-port=25565
online-mode=true
motd=Purpur ${MC_VERSION} on Codespaces
difficulty=normal
max-players=20
EOF
fi
sed -i 's/^enable-rcon=.*/enable-rcon=true/' "$SERVER_DIR/server.properties"
grep -q '^rcon.password=.\+' "$SERVER_DIR/server.properties" || printf 'rcon.password=mcpanel2026\n' >> "$SERVER_DIR/server.properties"
grep -q '^rcon.port=' "$SERVER_DIR/server.properties" || printf 'rcon.port=25575\n' >> "$SERVER_DIR/server.properties"
if [ -n "${SECRET_KEY:-}" ]; then SECRET="$SECRET_KEY"
elif [ -s "$PWD/secret.txt" ]; then SECRET="$(tr -d '\r\n' < "$PWD/secret.txt")"
else echo "ERROR: no playit secret" >&2; exit 1; fi
echo "==> Starting playit agent"
"$PLAYITD_BIN" --secret="$SECRET" --socket-path /tmp/playit.sock > "$SERVER_DIR/playit.log" 2>&1 &
PLAYIT_PID=$!
echo "==> Starting Purpur ${MC_VERSION}"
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
wait -n "$PLAYIT_PID" "$MC_PID"

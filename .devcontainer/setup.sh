#!/usr/bin/env bash
# Первичная подготовка Codespace (Ubuntu x86_64).
set -euo pipefail

cd "$(dirname "$0")/.."
SUDO=""
if [ "$(id -u)" -ne 0 ]; then SUDO="sudo"; fi

echo "[ SETUP ] Обновление apt ..."
$SUDO apt-get update -qq
$SUDO DEBIAN_FRONTEND=noninteractive apt-get install -y -qq \
  screen curl ca-certificates unzip python3-pip \
  openjdk-8-jre-headless openjdk-17-jre-headless openjdk-21-jre-headless

echo "[ SETUP ] Установка Python-зависимостей ..."
python3 -m pip install --quiet --upgrade pip
python3 -m pip install --quiet -r requirements.txt

echo "[ SETUP ] Подготовка ./Minecraft-server, playit-cli и Java 25 (x86_64) ..."
python3 -m core.cli setup
python3 -c "from core.java import java_binary; print('[ JAVA ]', java_binary(25))"

echo "[ SETUP ] Запуск Streamlit (8501) и Jupyter (8888) ..."
python3 -m core.cli ui

echo "[ SETUP ] Готово. Порты: 8501 (Streamlit), 8888 (Jupyter)."

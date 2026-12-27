"""Подбор и установка стандартных x86_64 OpenJDK/Temurin для Minecraft."""
from __future__ import annotations

import os
import re
import subprocess
import tempfile
from pathlib import Path

JVM_DIR = Path("/usr/lib/jvm")
ARCH = "amd64"  # Codespaces: Ubuntu x86_64

# Явные пути к бинарникам вместо update-alternatives: версия Java гарантированно
# совпадает с требованиями сервера. Для Java 25 используется официальный
# Temurin JRE x86_64 (Ubuntu 24.04 не всегда содержит openjdk-25 в apt).
JAVA_PATHS = {
    8: JVM_DIR / "java-8-openjdk-amd64" / "bin" / "java",
    11: JVM_DIR / "java-11-openjdk-amd64" / "bin" / "java",
    17: JVM_DIR / "java-17-openjdk-amd64" / "bin" / "java",
    21: JVM_DIR / "java-21-openjdk-amd64" / "bin" / "java",
    25: Path("/opt/mci-java/temurin-25/bin/java"),
}
APT_PACKAGES = {
    8: "openjdk-8-jre-headless",
    11: "openjdk-11-jre-headless",
    17: "openjdk-17-jre-headless",
    21: "openjdk-21-jre-headless",
    25: "openjdk-25-jre-headless",
}
TEMURIN25_API = (
    "https://api.adoptium.net/v3/assets/latest/25/hotspot"
    "?architecture=x64&image_type=jre&os=linux&vendor=eclipse"
)
TEMURIN25_FALLBACK = (
    "https://github.com/adoptium/temurin25-binaries/releases/download/"
    "jdk-25.0.5.1%2B2/OpenJDK25U-jre_x64_linux_hotspot_25.0.5.1_2.tar.gz"
)


def version_tuple(version: str) -> tuple[int, int, int]:
    match = re.match(r"^(\d+)\.(\d+)(?:\.(\d+))?", str(version).strip())
    if match:
        return (int(match.group(1)), int(match.group(2)), int(match.group(3) or 0))
    # Современные снапшоты (26w.. и новее) требуют новейшую Java
    return (26, 0, 0)


def required_java(server_type: str, version: str) -> int:
    """Возвращает старший номер Java, нужный для данной версии/ЯП."""
    stype = server_type.lower()
    if stype == "velocity":
        return 21
    if stype == "mohist":
        vt = version_tuple(version)
        if vt[:2] in ((1, 7), (1, 12)):
            return 8
        if vt[:2] == (1, 16):
            return 11
        return 17
    vt = version_tuple(version)
    # Minecraft 26.x+ (и новые снапшоты) требует Java 25 (class file 69.0)
    if vt[0] >= 26:
        return 25
    if vt >= (1, 20, 5):
        return 21
    if vt >= (1, 17):
        return 17
    return 8


def _install_temurin25() -> Path:
    import requests

    url = TEMURIN25_FALLBACK
    try:
        resp = requests.get(
            TEMURIN25_API, timeout=30,
            headers={"User-Agent": "MineColab-Codespaces/1.0"},
        )
        resp.raise_for_status()
        asset = resp.json()
        if asset:
            url = asset[0]["binary"]["package"]["link"]
    except Exception as exc:
        print(f"[ JAVA ] Adoptium API недоступен ({exc}), используется закреплённая ссылка", flush=True)

    print(f"[ JAVA ] Установка Temurin JRE 25 (x86_64) ...", flush=True)
    dest = Path("/opt/mci-java/temurin-25")
    subprocess.run(["sudo", "mkdir", "-p", str(dest)], check=True)
    with tempfile.TemporaryDirectory() as td:
        tarball = Path(td) / "temurin25.tar.gz"
        dl = requests.get(url, timeout=300,
                          headers={"User-Agent": "MineColab-Codespaces/1.0"})
        dl.raise_for_status()
        tarball.write_bytes(dl.content)
        subprocess.run(
            ["sudo", "tar", "-xzf", str(tarball), "-C", str(dest), "--strip-components=1"],
            check=True,
        )
    subprocess.run(["sudo", "chmod", "-R", "a+rX", str(dest)], check=False)
    path = JAVA_PATHS[25]
    if not path.is_file():
        raise RuntimeError(f"Temurin 25 не распакован в {dest}")
    return path


def java_binary(major: int, auto_install: bool = True) -> Path:
    """Проверяет наличие Java <major> (x86_64) и при необходимости ставит её."""
    if major not in JAVA_PATHS:
        raise ValueError(f"Неподдерживаемая версия Java: {major}")
    path = JAVA_PATHS[major]
    if path.is_file() and os.access(path, os.X_OK):
        return path
    if major == 25:
        apt_path = JVM_DIR / "java-25-openjdk-amd64" / "bin" / "java"
        if apt_path.is_file() and os.access(apt_path, os.X_OK):
            return apt_path
    if not auto_install:
        return path

    if major == 25:
        # Сначала пробуем apt, если репозиторий уже содержит openjdk-25
        subprocess.run(["sudo", "apt-get", "update", "-qq"], check=False)
        installed = subprocess.run(
            ["sudo", "DEBIAN_FRONTEND=noninteractive", "apt-get", "install",
             "-y", "-qq", APT_PACKAGES[25]],
            check=False,
        )
        if installed.returncode == 0 and apt_path.is_file():
            return apt_path
        return _install_temurin25()

    pkg = APT_PACKAGES[major]
    print(f"[ JAVA ] Установка {pkg} (x86_64) ...", flush=True)
    subprocess.run(["sudo", "apt-get", "update", "-qq"], check=False)
    result = subprocess.run(
        ["sudo", "DEBIAN_FRONTEND=noninteractive", "apt-get", "install", "-y", "-qq", pkg],
        check=False,
    )
    if result.returncode != 0 or not path.is_file():
        alt = JVM_DIR / f"java-{major}-openjdk-{ARCH}" / "bin" / "java"
        if alt.is_file():
            return alt
        raise RuntimeError(
            f"Не удалось установить {pkg}. Проверьте доступность репозитория Ubuntu universe."
        )
    return path


def installed_javas() -> list[int]:
    found = [major for major, path in JAVA_PATHS.items() if path.is_file()]
    if (JVM_DIR / "java-25-openjdk-amd64" / "bin" / "java").is_file() and 25 not in found:
        found.append(25)
    return sorted(found)


def java_version_string(java_bin: Path) -> str:
    try:
        out = subprocess.run(
            [str(java_bin), "-version"], capture_output=True, text=True, timeout=10
        )
        return (out.stderr or out.stdout).splitlines()[0].strip()
    except (OSError, subprocess.SubprocessError):
        return "неизвестно"


def ensure_java_for(server_type: str, version: str) -> Path:
    return java_binary(required_java(server_type, version))


def find_java_on_path() -> str | None:
    import shutil
    return shutil.which("java")

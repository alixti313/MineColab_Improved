"""Подбор и установка стандартных x86_64 OpenJDK для Minecraft."""
from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path

JVM_DIR = Path("/usr/lib/jvm")
ARCH = "amd64"  # Codespaces: Ubuntu x86_64

# Используем явные пути к бинарникам вместо update-alternatives, чтобы
# Parallel GC / Aikar flags и версия Java гарантированно совпадали с запросом.
JAVA_PATHS = {
    8: JVM_DIR / "java-8-openjdk-amd64" / "bin" / "java",
    11: JVM_DIR / "java-11-openjdk-amd64" / "bin" / "java",
    17: JVM_DIR / "java-17-openjdk-amd64" / "bin" / "java",
    21: JVM_DIR / "java-21-openjdk-amd64" / "bin" / "java",
}


def version_tuple(version: str) -> tuple[int, int, int]:
    match = re.match(r"^(\d+)\.(\d+)(?:\.(\d+))?", str(version).strip())
    if match:
        return (int(match.group(1)), int(match.group(2)), int(match.group(3) or 0))
    # Снапшоты вроде 25w02a требуют новейшую Java
    return (1, 21, 0)


def required_java(server_type: str, version: str) -> int:
    """Возвращает старший номер Java, нужный для данной версии/ЯП."""
    stype = server_type.lower()
    if stype == "velocity":
        return 17
    if stype == "mohist":
        vt = version_tuple(version)
        if vt[:2] in ((1, 7), (1, 12)):
            return 8
        if vt[:2] == (1, 16):
            return 11
        return 17
    vt = version_tuple(version)
    if vt >= (1, 20, 5) or vt[0] >= 2:
        return 21
    if vt >= (1, 17):
        return 17
    return 8


def java_binary(major: int, auto_install: bool = True) -> Path:
    """Проверяет наличие OpenJDK <major> (x86_64) и при необходимости ставит через apt."""
    if major not in JAVA_PATHS:
        raise ValueError(f"Неподдерживаемая версия Java: {major}")
    path = JAVA_PATHS[major]
    if path.is_file() and os.access(path, os.X_OK):
        return path
    if not auto_install:
        return path

    pkg = f"openjdk-{major}-jre-headless"
    print(f"[ JAVA ] Установка {pkg} (x86_64) ...", flush=True)
    subprocess.run(["sudo", "apt-get", "update", "-qq"], check=False)
    result = subprocess.run(
        ["sudo", "DEBIAN_FRONTEND=noninteractive", "apt-get", "install", "-y", "-qq", pkg],
        check=False,
    )
    if result.returncode != 0 or not path.is_file():
        # На некоторых Ubuntu openjdk-8 доступен только с компонентом universe
        alt = Path("/usr/lib/jvm") / f"java-{major}-openjdk-{ARCH}" / "bin" / "java"
        if alt.is_file():
            return alt
        raise RuntimeError(
            f"Не удалось установить {pkg}. Проверьте доступность репозитория Ubuntu universe."
        )
    return path


def installed_javas() -> list[int]:
    return [major for major, path in JAVA_PATHS.items() if path.is_file()]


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
    return shutil.which("java")

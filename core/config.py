"""Пути, конфигурация и определение доступной ОЗУ.

Все пользовательские данные (миры, конфиги, JAR, секрет playit, логи)
хранятся в одной постоянной директории ``./Minecraft-server`` внутри
/workspaces/<repo>, которая сохраняется при остановке/перезапуске Codespace.
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = Path(
    os.environ.get("MINECRAFT_DATA_DIR", str(REPO_ROOT / "Minecraft-server"))
).expanduser().resolve()

LOGS_DIR = DATA_DIR / "logs"
PLAYIT_DIR = DATA_DIR / "playit"
BIN_DIR = DATA_DIR / "bin"
BACKUPS_DIR = DATA_DIR / "backups"
INCOMING_DIR = DATA_DIR / "incoming"

SERVERCONFIG = DATA_DIR / "serverconfig.txt"
USER = DATA_DIR / "user.txt"

PLAYIT_SOCKET = PLAYIT_DIR / "playit.sock"
PLAYIT_SECRET = PLAYIT_DIR / "playit.toml"
PLAYIT_PID = PLAYIT_DIR / "playitd.pid"
PLAYIT_LOG = LOGS_DIR / "playit.log"

DEFAULT_SERVERCONFIG: dict[str, Any] = {
    "server_list": [],
    "ram_mb": 0,  # 0 = определять автоматически
    "tunnel_service": "playit",
    "playit_address": "",
    "playit_proxy": {"secretkey": ""},
    "ngrok_proxy": {"authtoken": "", "region": ""},
    "zrok_proxy": {"authtoken": ""},
    "localtonet_proxy": {"authtoken": ""},
}
DEFAULT_USER: dict[str, Any] = {
    "choose": True,
    "user": {"authtoken": ""},
}


def ensure_dirs() -> None:
    """Создаёт структуру постоянной директории данных."""
    for directory in (DATA_DIR, LOGS_DIR, PLAYIT_DIR, BIN_DIR, BACKUPS_DIR, INCOMING_DIR):
        directory.mkdir(parents=True, exist_ok=True)
    if not SERVERCONFIG.exists():
        save_json(SERVERCONFIG, DEFAULT_SERVERCONFIG.copy())
    if not USER.exists():
        save_json(USER, DEFAULT_USER.copy())


def ensure_owner(username: str = "Admin") -> str:
    """Гарантирует наличие владельца для локального доступа без логина."""
    data = load_user()
    users = data.setdefault("user", {})
    for name, info in users.items():
        if name != "authtoken" and isinstance(info, dict) and info.get("permission", {}).get("owner"):
            return name
    users[username] = {
        "permission": {
            "console": True, "software": True, "log viewing": True, "players": True,
            "plugins/mods": True, "world": True, "server settings": True, "owner": True,
        },
        "user_id": [],
        "server_in_use": "",
    }
    data.setdefault("choose", True)
    save_user(data)
    return username


def load_json(path: Path, default: Any = None) -> Any:
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError):
        return default if default is not None else {}


def save_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    tmp.replace(path)


def load_serverconfig() -> dict[str, Any]:
    cfg = load_json(SERVERCONFIG, {})
    merged = {**DEFAULT_SERVERCONFIG, **cfg}
    for key in ("playit_proxy", "ngrok_proxy", "zrok_proxy", "localtonet_proxy"):
        merged[key] = {**DEFAULT_SERVERCONFIG[key], **cfg.get(key, {})}
    return merged


def save_serverconfig(cfg: dict[str, Any]) -> None:
    save_json(SERVERCONFIG, cfg)


def load_user() -> dict[str, Any]:
    data = load_json(USER, {})
    return {**DEFAULT_USER, **data, "user": {**DEFAULT_USER["user"], **data.get("user", {})}}


def save_user(data: dict[str, Any]) -> None:
    save_json(USER, data)


def server_dir(server_name: str) -> Path:
    """Возвращает путь к каталогу сервера, запрещая выход за пределы DATA_DIR."""
    clean = re.sub(r"[^A-Za-z0-9_.-]", "_", str(server_name)).strip(".")
    if not clean:
        raise ValueError("Пустое имя сервера")
    path = (DATA_DIR / clean).resolve()
    if path.parent != DATA_DIR.resolve():
        raise ValueError(f"Недопустимое имя сервера: {server_name}")
    return path


def colabconfig_path(server_name: str) -> Path:
    return server_dir(server_name) / "colabconfig.txt"


def load_colabconfig(server_name: str) -> dict[str, Any]:
    return load_json(colabconfig_path(server_name), {"server_type": False})


def save_colabconfig(server_name: str, cfg: dict[str, Any]) -> None:
    save_json(colabconfig_path(server_name), cfg)


def total_ram_mb() -> int:
    """Определяет лимит ОЗУ контейнера (cgroup v2/v1 или /proc/meminfo)."""
    limits: list[int] = []

    for cgroup_file in ("/sys/fs/cgroup/memory.max", "/sys/fs/cgroup/memory/memory.limit_in_bytes"):
        try:
            raw = Path(cgroup_file).read_text(encoding="utf-8").strip()
            if raw.isdigit():
                value = int(raw) // (1024 * 1024)
                if value > 0 and value < 10_000_000:
                    limits.append(value)
        except OSError:
            pass

    try:
        for line in Path("/proc/meminfo").read_text(encoding="utf-8").splitlines():
            if line.startswith("MemTotal:"):
                parts = line.split()
                if len(parts) >= 2 and parts[1].isdigit():
                    limits.append(int(parts[1]) // 1024)
                break
    except OSError:
        pass

    return max(512, min(limits) if limits else 4096)


def detect_ram_mb() -> int:
    """Безопасное значение ОЗУ по умолчанию: ~50% доступной памяти."""
    env = os.environ.get("MINECRAFT_RAM_MB", "").strip()
    if env.isdigit() and int(env) > 0:
        return int(env)
    return max(512, min(12 * 1024, (total_ram_mb() * 50) // 100))


def get_ram_mb(server_name: str | None = None, requested: int | str | None = None) -> int:
    """Приоритет: явный аргумент → MINECRAFT_RAM_MB → colabconfig → serverconfig → авто."""
    if requested is not None and str(requested).strip().isdigit():
        return max(256, int(str(requested).strip()))
    env = os.environ.get("MINECRAFT_RAM_MB", "").strip()
    if env.isdigit() and int(env) > 0:
        return int(env)
    if server_name:
        cfg = load_colabconfig(server_name)
        ram = cfg.get("ram_mb", 0)
        if isinstance(ram, (int, float)) and int(ram) > 0:
            return int(ram)
    cfg = load_serverconfig()
    ram = cfg.get("ram_mb", 0)
    if isinstance(ram, (int, float)) and int(ram) > 0:
        return int(ram)
    return detect_ram_mb()


def ram_warning(ram_mb: int) -> str | None:
    total = total_ram_mb()
    if ram_mb >= total - 256:
        return (
            f"Выделено {ram_mb} МБ при доступных ~{total} МБ: "
            "сервер, Streamlit, Jupyter и playit могут не поместиться в память. "
            "Рекомендуется не более ~50% ОЗУ."
        )
    return None


def is_codespaces() -> bool:
    return os.environ.get("CODESPACES", "").lower() == "true"


def access_pin() -> str:
    """PIN для друзей (режим «только запуск»). Пусто = без ограничений."""
    return os.environ.get("STREAMLIT_ACCESS_PIN", "").strip()


def owner_pin() -> str:
    """PIN владельца (полный доступ, запоминается cookie в браузере)."""
    return os.environ.get("STREAMLIT_OWNER_PIN", "").strip()


def owner_token_path() -> Path:
    return DATA_DIR / ".owner_token"


def ensure_owner_token() -> str:
    """Постоянный секрет владельца для cookie (лежит рядом с данными сервера)."""
    import secrets
    path = owner_token_path()
    if path.is_file():
        token = path.read_text(encoding="utf-8").strip()
        if token:
            return token
    token = secrets.token_hex(32)
    path.write_text(token, encoding="utf-8")
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    return token


def format_path(path: Path) -> str:
    try:
        return str(path.relative_to(REPO_ROOT))
    except ValueError:
        return str(path)

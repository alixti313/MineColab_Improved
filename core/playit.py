"""Установка и управление playit.gg (playit-cli + playitd, Linux x86_64).

В Codespaces нет systemd, поэтому используется автономный демон playitd с
--socket-path и --secret-path внутри ./Minecraft-server/playit. Секрет агента
сохраняется рядом с данными сервера и не теряется при остановке Codespace.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path

from . import config

RELEASE_API = "https://api.github.com/repos/playit-cloud/playit-agent/releases/latest"
FALLBACK_TAG = "v2.1.1"
ASSETS = {
    "playit": "playit-cli-linux-amd64",   # CLI
    "playitd": "playit-linux-amd64",      # демон
}
USER_AGENT = "MineColab-Codespaces/1.0"


def _http_get(url: str, timeout: int = 20) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def latest_tag() -> str:
    try:
        data = json.loads(_http_get(RELEASE_API).decode("utf-8"))
        tag = data.get("tag_name")
        if isinstance(tag, str) and tag.startswith("v"):
            return tag
    except (urllib.error.URLError, ValueError, KeyError):
        pass
    return FALLBACK_TAG


def _verify_elf_x86_64(path: Path) -> None:
    with open(path, "rb") as f:
        header = f.read(20)
    if len(header) < 20 or header[:4] != b"\x7fELF" or header[4] != 2 or header[18] != 62:
        path.unlink(missing_ok=True)
        raise RuntimeError(f"{path.name} не является 64-битным x86_64 ELF-бинарником")


def install(force: bool = False) -> dict[str, Path]:
    """Скачивает официальные статические x86_64 бинарники playit-cli и playitd."""
    import platform

    machine = platform.machine().lower()
    if machine not in ("x86_64", "amd64"):
        raise RuntimeError(
            f"Обнаружена архитектура {machine}. Требуется Ubuntu x86_64 (/amd64)."
        )
    config.ensure_dirs()
    tag = os.environ.get("PLAYIT_VERSION", "").strip() or latest_tag()
    paths: dict[str, Path] = {}
    for name, asset in ASSETS.items():
        dest = config.BIN_DIR / name
        if dest.is_file() and not force:
            paths[name] = dest
            continue
        url = f"https://github.com/playit-cloud/playit-agent/releases/download/{tag}/{asset}"
        tmp = config.BIN_DIR / f".{name}.download"
        print(f"[ PLAYIT ] Скачивание {asset} ({tag}) ...", flush=True)
        try:
            tmp.write_bytes(_http_get(url, timeout=120))
        except urllib.error.URLError as exc:
            tmp.unlink(missing_ok=True)
            raise RuntimeError(f"Не удалось скачать {url}: {exc}") from exc
        _verify_elf_x86_64(tmp)
        tmp.chmod(0o755)
        tmp.replace(dest)
        paths[name] = dest
    return paths


def binaries() -> tuple[Path, Path]:
    cli = config.BIN_DIR / "playit"
    daemon = config.BIN_DIR / "playitd"
    if not cli.is_file() or not daemon.is_file():
        return install()
    return cli, daemon


def _pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
        return True
    except (OSError, ProcessLookupError):
        return False


def daemon_running() -> bool:
    if config.PLAYIT_PID.is_file():
        try:
            pid = int(config.PLAYIT_PID.read_text(encoding="utf-8").strip())
            if _pid_alive(pid):
                return True
        except ValueError:
            pass
    return False


def _sync_secret_from_config() -> None:
    """Если секрет импортирован в serverconfig.txt, переносим его в playit.toml."""
    if config.PLAYIT_SECRET.exists():
        return
    secret = str(config.load_serverconfig().get("playit_proxy", {}).get("secretkey", "")).strip()
    if secret and re.fullmatch(r"[0-9a-fA-F]+", secret):
        config.PLAYIT_SECRET.write_text(f'secret_key = "{secret}"\n', encoding="utf-8")
        os.chmod(config.PLAYIT_SECRET, 0o600)


def start_daemon(force_restart: bool = False) -> bool:
    """Запускает playitd без systemd, с сокетом и секретом в ./Minecraft-server/playit."""
    config.ensure_dirs()
    cli, daemon = binaries()
    _sync_secret_from_config()
    if daemon_running() and not force_restart:
        return True
    if daemon_running() and force_restart:
        stop_daemon()

    config.PLAYIT_DIR.mkdir(parents=True, exist_ok=True)
    config.PLAYIT_SOCKET.unlink(missing_ok=True)
    cmd = [
        str(daemon),
        "--secret-path", str(config.PLAYIT_SECRET),
        "--socket-path", str(config.PLAYIT_SOCKET),
        "--log-path", str(config.PLAYIT_LOG),
    ]
    proc = subprocess.Popen(
        cmd,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )
    config.PLAYIT_PID.write_text(str(proc.pid), encoding="utf-8")
    deadline = time.time() + 20
    while time.time() < deadline:
        if config.PLAYIT_SOCKET.exists() and proc.poll() is None:
            return True
        if proc.poll() is not None:
            raise RuntimeError(
                f"playitd завершился с кодом {proc.returncode}. См. {config.PLAYIT_LOG}"
            )
        time.sleep(0.3)
    raise RuntimeError(f"playitd не создал сокет {config.PLAYIT_SOCKET}. См. {config.PLAYIT_LOG}")


def stop_daemon() -> None:
    cli, _ = binaries()
    if config.PLAYIT_SOCKET.exists():
        try:
            subprocess.run(
                [str(cli), "--socket-path", str(config.PLAYIT_SOCKET), "stop"],
                capture_output=True, text=True, timeout=10,
            )
        except (OSError, subprocess.SubprocessError):
            pass
    if config.PLAYIT_PID.is_file():
        try:
            pid = int(config.PLAYIT_PID.read_text(encoding="utf-8").strip())
            if _pid_alive(pid):
                os.kill(pid, 15)
        except (ValueError, OSError):
            pass
    for _ in range(20):
        if not daemon_running():
            break
        time.sleep(0.2)
    config.PLAYIT_PID.unlink(missing_ok=True)
    config.PLAYIT_SOCKET.unlink(missing_ok=True)


def _cli(*args: str, timeout: int = 30) -> subprocess.CompletedProcess[str]:
    start_daemon()
    cli, _ = binaries()
    cmd = [str(cli), "--socket-path", str(config.PLAYIT_SOCKET), *args]
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)


def status() -> str:
    res = _cli("status")
    return (res.stdout + res.stderr).strip() or "Нет ответа от playitd"


def claim_start() -> tuple[str, str]:
    """Генерирует код привязки и возвращает (код, ссылка для подтверждения)."""
    start_daemon()
    cli, _ = binaries()
    res = subprocess.run(
        [str(cli), "claim", "generate"], capture_output=True, text=True, timeout=20
    )
    match = re.search(r"\b([0-9a-f]{10})\b", res.stdout.lower())
    if not match:
        raise RuntimeError(f"Не удалось получить claim-код: {res.stdout} {res.stderr}")
    code = match.group(1)
    url_res = subprocess.run(
        [str(cli), "claim", "url", code], capture_output=True, text=True, timeout=20
    )
    url_match = re.search(r"https://playit\.gg/claim/[0-9a-f]+", url_res.stdout)
    url = url_match.group(0) if url_match else f"https://playit.gg/claim/{code}"
    return code, url


def claim_exchange(code: str, wait: int = 90) -> str:
    """Обменивает подтверждённый код на secret key и сохраняет его локально."""
    start_daemon()
    cli, _ = binaries()
    res = subprocess.run(
        [str(cli), "claim", "exchange", code, "--wait", str(wait)],
        capture_output=True, text=True, timeout=wait + 30,
    )
    match = re.search(r"\b([0-9a-f]{64,})\b", (res.stdout + res.stderr).lower())
    if not match:
        raise RuntimeError(
            "Не удалось получить секретный ключ. Убедитесь, что вы подтвердили "
            "заявку в браузере, и повторите попытку.\n" + (res.stdout + res.stderr).strip()
        )
    secret = match.group(1)
    save_secret(secret)
    return secret


def save_secret(secret: str) -> None:
    """Сохраняет секрет агента и в playit.toml, и в serverconfig.txt (для совместимости)."""
    secret = secret.strip().strip('"')
    if not re.fullmatch(r"[0-9a-fA-F]+", secret):
        raise ValueError("Некорректный формат secret key (ожидается HEX-строка)")
    config.ensure_dirs()
    config.PLAYIT_SECRET.write_text(f'secret_key = "{secret}"\n', encoding="utf-8")
    os.chmod(config.PLAYIT_SECRET, 0o600)
    cfg = config.load_serverconfig()
    cfg.setdefault("playit_proxy", {})["secretkey"] = secret
    config.save_serverconfig(cfg)
    start_daemon(force_restart=True)


def reset_secret() -> None:
    """Сбрасывает привязку агента для повторной настройки."""
    cli, _ = binaries()
    if config.PLAYIT_SOCKET.exists():
        subprocess.run(
            [str(cli), "--socket-path", str(config.PLAYIT_SOCKET), "reset"],
            capture_output=True, text=True, timeout=15,
        )
    config.PLAYIT_SECRET.unlink(missing_ok=True)
    cfg = config.load_serverconfig()
    cfg.setdefault("playit_proxy", {})["secretkey"] = ""
    config.save_serverconfig(cfg)
    start_daemon(force_restart=True)


def has_secret() -> bool:
    if config.PLAYIT_SECRET.is_file():
        return bool(re.search(r'secret_key\s*=\s*"[0-9a-fA-F]+"', config.PLAYIT_SECRET.read_text(encoding="utf-8")))
    return bool(config.load_serverconfig().get("playit_proxy", {}).get("secretkey"))


def logs(tail: int = 60) -> str:
    if not config.PLAYIT_LOG.is_file():
        return "(лог playit пока пуст)"
    lines = config.PLAYIT_LOG.read_text(encoding="utf-8", errors="replace").splitlines()
    return "\n".join(lines[-tail:])


def dashboard_url() -> str:
    return "https://playit.gg/account/tunnels"

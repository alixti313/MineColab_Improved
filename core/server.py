"""Запуск, остановка и обслуживание Minecraft-сервера."""
from __future__ import annotations

import os
import shlex
import shutil
import signal
import subprocess
import sys
import time
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Any

import requests

from . import config, java, playit

SCREEN_PREFIX = "mci_"
AIKAR_FLAGS = (
    "-XX:+UseG1GC -XX:+ParallelRefProcEnabled -XX:MaxGCPauseMillis=200 "
    "-XX:+UnlockExperimentalVMOptions -XX:+DisableExplicitGC -XX:+AlwaysPreTouch "
    "-XX:G1NewSizePercent=30 -XX:G1MaxNewSizePercent=40 -XX:G1HeapRegionSize=8M "
    "-XX:G1ReservePercent=20 -XX:G1HeapWastePercent=5 -XX:G1MixedGCCountTarget=4 "
    "-XX:InitiatingHeapOccupancyPercent=15 -XX:G1MixedGCLiveThresholdPercent=90 "
    "-XX:G1RSetUpdatingPauseTimePercent=5 -XX:SurvivorRatio=32 "
    "-XX:+PerfDisableSharedMem -XX:MaxTenuringThreshold=1 "
    "-Dusing.aikars.flags=https://mcflags.emc.gs -Daikars.new.flags=true"
).split()
VELOCITY_FLAGS = (
    "-XX:+UseG1GC -XX:G1HeapRegionSize=4M -XX:+UnlockExperimentalVMOptions "
    "-XX:+ParallelRefProcEnabled -XX:+AlwaysPreTouch -XX:MaxInlineLevel=15"
).split()

_PROCS: dict[str, subprocess.Popen[Any]] = {}


def _pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
        return True
    except (OSError, ProcessLookupError):
        return False


def pid_file(server_name: str) -> Path:
    return config.server_dir(server_name) / "server.pid"


def screen_session(server_name: str) -> str:
    return SCREEN_PREFIX + config.server_dir(server_name).name


def is_running(server_name: str) -> bool:
    pf = pid_file(server_name)
    if pf.is_file():
        try:
            pid = int(pf.read_text(encoding="utf-8").strip())
            if _pid_alive(pid):
                return True
        except ValueError:
            pass
    proc = _PROCS.get(server_name)
    return proc is not None and proc.poll() is None


def list_servers() -> list[str]:
    cfg = config.load_serverconfig()
    names = [n for n in cfg.get("server_list", []) if n]
    for entry in config.DATA_DIR.iterdir():
        if entry.is_dir() and (entry / "colabconfig.txt").is_file():
            if entry.name not in names:
                names.append(entry.name)
    return names


def _get(url: str, timeout: int = 30) -> requests.Response:
    resp = requests.get(url, timeout=timeout, headers={"User-Agent": "MineColab-Codespaces/1.0"})
    resp.raise_for_status()
    return resp


def server_versions(server_type: str) -> list[str] | str:
    """Список доступных версий для выбранного ЯП (или последняя release для vanilla)."""
    stype = server_type.lower()
    if stype == "vanilla" or stype == "snapshot":
        manifest = _get("https://launchermeta.mojang.com/mc/game/version_manifest.json").json()
        kind = "release" if stype == "vanilla" else "snapshot"
        if kind == "release":
            return manifest["latest"]["release"]
        return [hit["id"] for hit in manifest["versions"] if hit["type"] == "snapshot"][:60]
    if stype == "fabric":
        return [hit["version"] for hit in _get("https://meta.fabricmc.net/v2/versions/game").json() if hit["stable"]]
    if stype == "paper" or stype == "velocity" or stype == "folia":
        return _get(f"https://api.papermc.io/v2/projects/{stype}").json()["versions"]
    if stype == "purpur":
        return _get("https://api.purpurmc.org/v2/purpur").json()["versions"]
    if stype in ("mohist", "banner"):
        return _get(f"https://mohistmc.com/api/v2/projects/{stype}").json()["versions"]
    if stype == "arclight":
        return [hit["name"] for hit in _get("https://files.hypoglycemia.icu/v1/files/arclight/minecraft").json()["files"]]
    if stype == "forge":
        from bs4 import BeautifulSoup
        soup = BeautifulSoup(_get("https://files.minecraftforge.net/net/minecraftforge/forge/index.html").content, "html.parser")
        return [tag.text for tag in soup.find_all("a") if "." in tag.text and "\n" not in tag.text][:60]
    raise ValueError(f"Неизвестный тип сервера: {server_type}")


def download_jar_url(server_type: str, version: str) -> str:
    stype = server_type.lower()
    if stype in ("vanilla", "snapshot"):
        manifest = _get("https://launchermeta.mojang.com/mc/game/version_manifest.json").json()
        kind = "release" if stype == "vanilla" else "snapshot"
        for hit in manifest["versions"]:
            if hit["type"] == kind and hit["id"] == version:
                return _get(hit["url"]).json()["downloads"]["server"]["url"]
    elif stype in ("paper", "velocity", "folia"):
        build = _get(f"https://api.papermc.io/v2/projects/{stype}/versions/{version}").json()["builds"][-1]
        jar = _get(f"https://api.papermc.io/v2/projects/{stype}/versions/{version}/builds/{build}").json()["downloads"]["application"]["name"]
        return f"https://api.papermc.io/v2/projects/{stype}/versions/{version}/builds/{build}/downloads/{jar}"
    elif stype == "purpur":
        build = _get(f"https://api.purpurmc.org/v2/purpur/{version}").json()["builds"]["latest"]
        return f"https://api.purpurmc.org/v2/purpur/{version}/{build}/download"
    elif stype in ("mohist", "banner"):
        return _get(f"https://mohistmc.com/api/v2/projects/{stype}/{version}/builds").json()["builds"][-1]["url"]
    elif stype == "fabric":
        installer = _get("https://meta.fabricmc.net/v2/versions/installer").json()[0]["version"]
        loader = _get(f"https://meta.fabricmc.net/v2/versions/loader/{version}").json()[0]["loader"]["version"]
        return f"https://meta.fabricmc.net/v2/versions/loader/{version}/{loader}/{installer}/server/jar"
    elif stype == "forge":
        from bs4 import BeautifulSoup
        soup = BeautifulSoup(_get(f"https://files.minecraftforge.net/net/minecraftforge/forge/index_{version}.html").content, "html.parser")
        tag = str(soup.find("a", title="Installer"))
        link = tag[tag.find('"') + 1:]
        link = link[:link.find('"')]
        link = link[link.find("=") + 1:]
        return link[link.find("=") + 1:]
    elif stype == "arclight":
        loaders = _get(f"https://files.hypoglycemia.icu/v1/files/arclight/minecraft/{version}/loaders").json()["files"]
        names = [hit["name"] for hit in loaders]
        if not names:
            raise RuntimeError("Нет доступных сборок Arclight")
        return f"https://files.hypoglycemia.icu/v1/files/arclight/minecraft/{version}/loaders/{names[0]}/latest-stable"
    raise ValueError(f"Неподдерживаемый тип сервера: {server_type}")


def install_server(
    server_name: str,
    server_type: str = "vanilla",
    version: str | None = None,
    tunnel_service: str = "playit",
    ram_mb: int | None = None,
) -> dict[str, Any]:
    """Создаёт каталог сервера, скачивает JAR и записывает конфигурацию."""
    config.ensure_dirs()
    sdir = config.server_dir(server_name)
    if sdir.exists() and any(sdir.iterdir()):
        raise FileExistsError(f"Сервер '{server_name}' уже существует в {sdir}")
    sdir.mkdir(parents=True, exist_ok=True)
    (sdir / "logs").mkdir(exist_ok=True)

    if version in (None, "", "vanilla - latest_version"):
        version = server_versions(server_type)
        if isinstance(version, list):
            version = version[0]
    jar_name = "forge-installer.jar" if server_type == "forge" else "server.jar"
    url = download_jar_url(server_type, str(version))
    print(f"[ SERVER ] Скачивание {server_type} {version} -> {sdir / jar_name}", flush=True)
    resp = _get(url, timeout=180)
    (sdir / jar_name).write_bytes(resp.content)

    cfg = {
        "server_type": server_type,
        "server_version": str(version),
        "tunnel_service": tunnel_service,
        "ram_mb": int(ram_mb or config.get_ram_mb()),
    }
    config.save_colabconfig(server_name, cfg)
    serverconfig = config.load_serverconfig()
    if server_name not in serverconfig["server_list"]:
        serverconfig["server_list"].append(server_name)
    config.save_serverconfig(serverconfig)
    return cfg


def delete_server(server_name: str) -> None:
    if is_running(server_name):
        stop_server(server_name)
    sdir = config.server_dir(server_name)
    if sdir.exists():
        shutil.rmtree(sdir)
    cfg = config.load_serverconfig()
    cfg["server_list"] = [n for n in cfg.get("server_list", []) if n != server_name]
    config.save_serverconfig(cfg)


def jar_name(server_name: str) -> str | None:
    sdir = config.server_dir(server_name)
    cfg = config.load_colabconfig(server_name)
    stype = cfg.get("server_type", "")
    if stype == "forge":
        candidates = [p for p in sdir.glob("*.jar") if "forge" in p.name.lower() and "installer" not in p.name.lower()]
        return candidates[0].name if candidates else None
    if (sdir / "server.jar").is_file():
        return "server.jar"
    candidates = [p.name for p in sdir.glob("*.jar") if "installer" not in p.name.lower()]
    return candidates[0] if candidates else None


def jvm_args(ram_mb: int, server_type: str, java_major: int) -> list[str]:
    args = [f"-Xms{ram_mb}M", f"-Xmx{ram_mb}M", "-server"]
    stype = str(server_type).lower()
    if stype in ("paper", "purpur", "arclight"):
        args += AIKAR_FLAGS
    elif stype == "velocity":
        args += VELOCITY_FLAGS
    if java_major <= 8:
        args += [
            "-Xloggc:logs/gc.log", "-verbose:gc", "-XX:+PrintGCDetails",
            "-XX:+PrintGCDateStamps", "-XX:+PrintGCTimeStamps",
            "-XX:+UseGCLogFileRotation", "-XX:NumberOfGCLogFiles=5", "-XX:GCLogFileSize=1M",
        ]
    else:
        args += ["-Xlog:gc*:file=logs/gc.log:time,uptime:filecount=5,filesize=1M"]
    return args


def _has_screen() -> bool:
    return shutil.which("screen") is not None


def _start_legacy_tunnel(tunnel: str) -> str:
    """Опциональная поддержка cloudflared/ngrok; основной туннель — playit."""
    if tunnel == "argo":
        binary = config.BIN_DIR / "cloudflared-linux-amd64"
        if not binary.is_file():
            binary.write_bytes(_get("https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-amd64", timeout=120).content)
            binary.chmod(0o755)
        log = open(config.LOGS_DIR / "argo.log", "ab")
        subprocess.Popen(
            [str(binary), "tunnel", "--url", "tcp://127.0.0.1:25565"],
            stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, start_new_session=True,
        )
        return "argo (cloudflared) запущен, адрес см. в " + str(config.LOGS_DIR / "argo.log")
    if tunnel == "ngrok":
        try:
            from pyngrok import conf, ngrok
        except ImportError:
            return "ngrok не установлен (pip install pyngrok)"
        scfg = config.load_serverconfig()
        proxy = scfg.get("ngrok_proxy", {})
        if proxy.get("authtoken"):
            conf.get_default().auth_token = proxy["authtoken"]
        if proxy.get("region"):
            conf.get_default().region = proxy["region"]
        public_url = ngrok.connect(25565, "tcp")
        return f"ngrok: {public_url}"
    if tunnel and tunnel != "playit":
        return (f"Туннель '{tunnel}' в Codespaces не автонастраивается; "
                "рекомендуется playit.gg. Сервер запущен без туннеля.")
    return ""


def start_server(server_name: str, ram_mb: int | None = None, start_tunnel: bool = True) -> dict[str, Any]:
    """Запускает сервер в фоне (screen на Linux) и при необходимости туннель playit."""
    config.ensure_dirs()
    cfg = config.load_colabconfig(server_name)
    if cfg.get("server_type") is False:
        raise RuntimeError(f"Сервер '{server_name}' не найден")
    if is_running(server_name):
        return {"running": True, "already_running": True, "ram_mb": config.get_ram_mb(server_name, ram_mb)}

    sdir = config.server_dir(server_name)
    jar = jar_name(server_name)
    if jar is None:
        raise RuntimeError(f"В {sdir} не найден JAR-файл сервера")

    ram = int(config.get_ram_mb(server_name, ram_mb))
    stype = str(cfg.get("server_type", "vanilla"))
    version = str(cfg.get("server_version", ""))
    tunnel = str(cfg.get("tunnel_service", "playit"))
    jmajor = java.required_java(stype, version)
    jbin = java.java_binary(jmajor)

    # Mojang EULA принимается при первом запуске (как в оригинальном Notebook)
    eula = sdir / "eula.txt"
    if not eula.exists():
        eula.write_text("eula=true\n", encoding="utf-8")

    # Forge требует первичный запуск инсталлятора
    if stype == "forge" and (sdir / "forge-installer.jar").is_file() and jar == "forge-installer.jar":
        print("[ SERVER ] Установка Forge ...", flush=True)
        subprocess.run(
            [str(jbin), "-jar", "forge-installer.jar", "--installServer"],
            cwd=sdir, check=True, timeout=900,
        )
        jar = jar_name(server_name)
        if jar is None:
            raise RuntimeError("Forge-инсталлятор не создал серверный JAR")

    tunnel_note = ""
    if start_tunnel:
        if tunnel == "playit":
            playit.start_daemon()
            tunnel_note = "playit.gg запущен; адрес подключения смотрите в https://playit.gg/account/tunnels"
        else:
            tunnel_note = _start_legacy_tunnel(tunnel)

    args = " ".join([f'"{jbin}"', *jvm_args(ram, stype, jmajor), "-jar", f'"{jar}"', "nogui"])
    log_path = sdir / "logs" / "latest.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    pid_path = pid_file(server_name)

    if _has_screen():
        session = screen_session(server_name)
        # screen -dmS <session> -L -Logfile <log> bash -c 'cd <server>; echo $$ > pid; exec ...'
        wrapper = f"cd {shlex.quote(str(sdir))} && echo $$ > {shlex.quote(str(pid_path))} && exec {args}"
        cmd = [
            "screen", "-dmS", session, "-L", "-Logfile", str(log_path),
            "bash", "-c", wrapper,
        ]
        subprocess.run(cmd, check=True, cwd=str(sdir))
        deadline = time.time() + 15
        while time.time() < deadline and not pid_path.is_file():
            time.sleep(0.2)
    else:
        with open(log_path, "ab") as logf:
            proc = subprocess.Popen(
                [str(jbin), *jvm_args(ram, stype, jmajor), "-jar", jar, "nogui"],
                cwd=sdir, stdin=subprocess.PIPE, stdout=logf, stderr=subprocess.STDOUT,
                start_new_session=True,
            )
        _PROCS[server_name] = proc
        pid_path.write_text(str(proc.pid), encoding="utf-8")

    # Сохраняем выбранный объём ОЗУ в конфиг сервера
    cfg["ram_mb"] = ram
    config.save_colabconfig(server_name, cfg)
    return {
        "running": True,
        "ram_mb": ram,
        "java": f"Java {jmajor}",
        "java_path": str(jbin),
        "jar": jar,
        "tunnel": tunnel,
        "tunnel_note": tunnel_note,
        "pid": int(pid_path.read_text(encoding="utf-8").strip()) if pid_path.is_file() else None,
    }


def _screen_quote(text: str) -> str:
    return "'" + text.replace("'", "'\\''") + "'"


def send_command(server_name: str, command: str) -> bool:
    command = command.strip().replace("\r", "").replace("\n", " ")
    if not command:
        return False
    if _has_screen():
        res = subprocess.run(
            ["screen", "-S", screen_session(server_name), "-X", "stuff", command + "\n"],
            capture_output=True, text=True,
        )
        return res.returncode == 0
    proc = _PROCS.get(server_name)
    if proc and proc.stdin and not proc.stdin.closed:
        try:
            proc.stdin.write((command + "\n").encode("utf-8"))
            proc.stdin.flush()
            return True
        except OSError:
            return False
    return False


def stop_server(server_name: str, timeout: int = 60) -> bool:
    if not is_running(server_name):
        pid_file(server_name).unlink(missing_ok=True)
        return True
    pf = pid_file(server_name)
    try:
        pid = int(pf.read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        pid = None

    send_command(server_name, "stop")
    deadline = time.time() + timeout
    while time.time() < deadline:
        if not is_running(server_name):
            break
        time.sleep(0.5)

    if is_running(server_name):
        if pid:
            try:
                os.kill(pid, signal.SIGTERM)
            except OSError:
                pass
        time.sleep(3)
    if is_running(server_name) and pid:
        try:
            os.kill(pid, signal.SIGKILL)
        except OSError:
            pass
    if _has_screen():
        subprocess.run(["screen", "-S", screen_session(server_name), "-X", "quit"], capture_output=True)
    _PROCS.pop(server_name, None)
    pf.unlink(missing_ok=True)
    return not is_running(server_name)


def logs(server_name: str, tail: int = 200) -> str:
    path = config.server_dir(server_name) / "logs" / "latest.log"
    if not path.is_file():
        return ""
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    return "\n".join(lines[-tail:])


def read_properties(server_name: str) -> dict[str, str]:
    path = config.server_dir(server_name) / "server.properties"
    props: dict[str, str] = {}
    if path.is_file():
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                props[k.strip()] = v.strip()
    return props


def write_properties(server_name: str, props: dict[str, str]) -> None:
    path = config.server_dir(server_name) / "server.properties"
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [f"{k}={v}" for k, v in props.items()]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def import_world_from_zip(server_name: str, zip_path: str | Path, world: str = "world") -> Path:
    """Импортирует мир из локального ZIP внутри Codespace (без HTTP-загрузки).

    Поддерживает архив с одной папкой мира (level.dat), с папками
    world / world_nether / world_the_end или с файлами сразу в корне.
    """
    src = Path(zip_path).expanduser()
    if not src.is_absolute():
        src = (config.DATA_DIR / src).resolve()
    if not src.is_file():
        raise FileNotFoundError(f"ZIP-файл не найден: {src}")
    if src.suffix.lower() != ".zip":
        raise ValueError("Ожидается .zip архив с миром")

    sdir = config.server_dir(server_name)
    tmp = config.DATA_DIR / "tmp" / ("import_" + src.stem)
    if tmp.exists():
        shutil.rmtree(tmp)
    tmp.mkdir(parents=True, exist_ok=True)
    try:
        with zipfile.ZipFile(src) as zf:
            zf.extractall(tmp)
        entries = sorted(p for p in tmp.iterdir() if p.name != "__MACOSX")
        if not entries:
            raise RuntimeError("Архив пуст")
        target_world = sdir / world
        dirs = [p for p in entries if p.is_dir()]
        main = next((p for p in dirs if (p / "level.dat").is_file()), None) or (dirs[0] if dirs else None)

        if main is None:
            if target_world.is_dir():
                shutil.rmtree(target_world)
            target_world.mkdir(parents=True, exist_ok=True)
            for p in entries:
                shutil.move(str(p), str(target_world / p.name))
        else:
            for p in entries:
                dest = target_world if p == main else (sdir / p.name)
                if dest.exists():
                    if dest.is_dir():
                        shutil.rmtree(dest)
                    else:
                        dest.unlink()
                shutil.move(str(p), str(dest))

        props = read_properties(server_name)
        props["level-name"] = target_world.name
        write_properties(server_name, props)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return target_world


def set_server_icon(server_name: str, source: str | Path | bytes | object) -> Path:
    """Приводит изображение к валидному для Minecraft PNG 64x64 RGBA.

    Принимает путь, bytes или файловый объект Streamlit (PNG/JPG/WebP).
    Minecraft принимает только настоящий PNG 64x64; JPEG с расширением .png
    молча игнорируется.
    """
    import io
    from PIL import Image

    if isinstance(source, bytes):
        data = source
    elif hasattr(source, "read"):
        data = source.read()
    else:
        data = Path(source).read_bytes()
    img = Image.open(io.BytesIO(data)).convert("RGBA")
    if img.size != (64, 64):
        img = img.resize((64, 64), Image.Resampling.LANCZOS)
    dest = config.server_dir(server_name) / "server-icon.png"
    img.save(dest, format="PNG", optimize=True)
    return dest


def backup_server(server_name: str, label: str = "") -> Path:
    """Создаёт ZIP-архив каталога сервера в ./Minecraft-server/backups."""
    config.ensure_dirs()
    sdir = config.server_dir(server_name)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    name = f"{server_name}{('_' + label) if label else ''}_{stamp}.zip"
    out = config.BACKUPS_DIR / name
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for root, dirs, files in os.walk(sdir):
            dirs[:] = [d for d in dirs if d not in ("backups", "__pycache__")]
            for file in files:
                if file.endswith(".zip") or file == "server.pid":
                    continue
                full = Path(root) / file
                zf.write(full, full.relative_to(sdir.parent))
    return out

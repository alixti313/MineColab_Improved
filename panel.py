#!/usr/bin/env python3
"""Web control panel for a Minecraft server inside GitHub Codespaces.

Pure standard library. Features: RCON console, online-mode toggle, start/stop,
core & version switching, server create/delete, world backup/download.
"""
import html
import json
import os
from email import policy
from email.parser import BytesParser
import shutil
import socket
import struct
import subprocess
import sys
import time
import urllib.request
import zipfile
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, quote, urlparse

ROOT = os.path.dirname(os.path.abspath(__file__))
SERVER_DIR = os.path.join(ROOT, "server")
BACKUP_DIR = os.path.join(ROOT, "backups")
PUSH_REPO = os.path.join(ROOT, ".backup-git")
CORE_FILE = os.path.join(SERVER_DIR, "core.txt")
VERSION_FILE = os.path.join(SERVER_DIR, "version.txt")
RAM_FILE = os.path.join(SERVER_DIR, "ram.txt")
PROPS = os.path.join(SERVER_DIR, "server.properties")
LOG = os.path.join(SERVER_DIR, "logs", "latest.log")
PORT = 5000
PUBLIC_ADDRESS = "stalling-forth.tun.ply.gg"
HISTORY = []
VERSION_CACHE = {}
LAST_MESSAGE = ""


# ---------- helpers ----------

def get_json(url, timeout=15):
    with urllib.request.urlopen(url, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def read_config():
    core = open(CORE_FILE).read().strip() if os.path.exists(CORE_FILE) else "purpur"
    version = open(VERSION_FILE).read().strip() if os.path.exists(VERSION_FILE) else "26.2"
    return core, version


def write_text(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text.strip() + "\n")


def read_props():
    result = {}
    if os.path.exists(PROPS):
        with open(PROPS, encoding="utf-8", errors="replace") as fh:
            for line in fh:
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    key, value = line.split("=", 1)
                    result[key.strip()] = value.strip()
    return result


def write_prop(key, value):
    lines = []
    if os.path.exists(PROPS):
        with open(PROPS, encoding="utf-8", errors="replace") as fh:
            lines = fh.read().splitlines()
    for i, line in enumerate(lines):
        if line.strip().startswith(key + "="):
            lines[i] = f"{key}={value}"
            break
    else:
        lines.append(f"{key}={value}")
    write_text(PROPS, "\n".join(lines))


def server_running():
    # VS Code's Java language server also shows up as "java", so match the jar.
    proc = subprocess.run(["pgrep", "-af", "java"], capture_output=True, text=True)
    return any(
        marker in line
        for line in proc.stdout.splitlines()
        for marker in ("purpur-", "paper-", "vanilla-", "server.jar")
    )


def rcon(command):
    props = read_props()
    if props.get("enable-rcon", "false").lower() != "true":
        return "RCON выключен: enable-rcon=true в server.properties"
    password = props.get("rcon.password", "")
    port = int(props.get("rcon.port", "25575"))
    try:
        sock = socket.create_connection(("127.0.0.1", port), timeout=5)

        def packet(kind, payload):
            body = struct.pack("<ii", 1, kind) + payload.encode() + b"\0\0"
            return struct.pack("<i", len(body)) + body

        sock.sendall(packet(3, password))
        sock.recv(4096)
        sock.sendall(packet(2, command))
        data = sock.recv(65536)
        sock.close()
        if len(data) >= 12:
            length = struct.unpack("<i", data[:4])[0]
            answer = data[8:4 + length].rstrip(b"\0").decode(errors="replace")
            result = answer or "OK"
        else:
            result = "OK"
    except Exception as exc:  # noqa: BLE001 - panel must survive bad input
        result = f"Ошибка RCON: {exc}"
    HISTORY.append((command, result))
    del HISTORY[:-30]
    return result


def start_server():
    if server_running():
        return "Сервер уже запущен"
    subprocess.Popen("screen -S mc -dm bash start.sh", shell=True)
    return "Сервер запускается…"


def stop_server():
    core, version = read_config()
    jar = f"{core}-{version}.jar"
    rcon("save-all")  # best-effort graceful save
    subprocess.run(["pkill", "-9", "-f", jar], capture_output=True)
    subprocess.run(["bash", "-lc", "screen -S mc -X quit 2>/dev/null"], capture_output=True)
    for _ in range(60):
        if not server_running():
            break
        time.sleep(0.25)
    return "Сервер остановлен"


def restart_server():
    stop_server()
    return start_server()


# ---------- core / version management ----------

def versions_for(core):
    if core in VERSION_CACHE:
        return VERSION_CACHE[core]
    try:
        if core == "purpur":
            values = get_json("https://api.purpurmc.org/v2/purpur").get("versions", [])
            values = values[-30:]
        elif core == "paper":
            values = get_json("https://api.papermc.io/v2/projects/paper").get("versions", [])
            values = values[-30:]
        elif core == "vanilla":
            manifest = get_json("https://piston-meta.mojang.com/mc/game/version_manifest_v2.json")
            values = [v["id"] for v in manifest["versions"] if v["type"] == "release"][:30]
        else:
            values = []
    except Exception:
        values = []
    current = read_config()[1]
    if current not in values:
        values.insert(0, current)
    VERSION_CACHE[core] = values
    return values


def jar_url(core, version):
    if core == "purpur":
        return f"https://api.purpurmc.org/v2/purpur/{version}/latest/download"
    if core == "paper":
        build = get_json(
            f"https://api.papermc.io/v2/projects/paper/versions/{version}/builds/latest"
        )["build"]
        return (f"https://api.papermc.io/v2/projects/paper/versions/{version}/builds/"
                f"{build}/downloads/paper-{version}-{build}.jar")
    if core == "vanilla":
        manifest = get_json("https://piston-meta.mojang.com/mc/game/version_manifest_v2.json")
        entry = next(v for v in manifest["versions"] if v["id"] == version)
        return get_json(entry["url"])["downloads"]["server"]["url"]
    raise ValueError(f"Неизвестное ядро: {core}")


def ensure_defaults():
    if not os.path.exists(os.path.join(SERVER_DIR, "eula.txt")):
        write_text(os.path.join(SERVER_DIR, "eula.txt"), "eula=true")
    if not os.path.exists(PROPS):
        core, version = read_config()
        write_text(PROPS, "\n".join([
            "server-port=25565", "online-mode=true",
            f"motd={core} {version} on Codespaces",
            "difficulty=normal", "max-players=20",
        ]))
    write_prop("enable-rcon", "true")
    props = read_props()
    if not props.get("rcon.password"):
        write_prop("rcon.password", "mcpanel2026")
    if not props.get("rcon.port"):
        write_prop("rcon.port", "25575")
    if not os.path.exists(RAM_FILE):
        write_text(RAM_FILE, "4G")


def prepare(core=None, version=None):
    old_core, old_version = read_config()
    core = core or old_core
    version = version or old_version
    os.makedirs(SERVER_DIR, exist_ok=True)
    write_text(CORE_FILE, core)
    write_text(VERSION_FILE, version)
    jar = os.path.join(SERVER_DIR, f"{core}-{version}.jar")
    if not os.path.exists(jar) or os.path.getsize(jar) < 1000:
        url = jar_url(core, version)
        with urllib.request.urlopen(url, timeout=180) as response, open(jar, "wb") as out:
            shutil.copyfileobj(response, out)
    ensure_defaults()
    return jar


def create_server(core, version):
    stop_server()
    if os.path.isdir(SERVER_DIR):
        shutil.rmtree(SERVER_DIR)
    os.makedirs(SERVER_DIR, exist_ok=True)
    jar = prepare(core, version)
    start_server()
    return f"Сервер создан: {core} {version} ({os.path.basename(jar)})"


def delete_server():
    stop_server()
    if os.path.isdir(SERVER_DIR):
        shutil.rmtree(SERVER_DIR)
    return "Сервер и мир удалены"


# ---------- backups ----------

def make_backup(kind):
    os.makedirs(BACKUP_DIR, exist_ok=True)
    target = SERVER_DIR if kind == "all" else os.path.join(SERVER_DIR, "world")
    if not os.path.exists(target):
        return None
    name = f"{kind}-{datetime.now().strftime('%Y%m%d-%H%M%S')}.zip"
    path = os.path.join(BACKUP_DIR, name)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        for root, _dirs, files in os.walk(target):
            for filename in files:
                full = os.path.join(root, filename)
                archive.write(full, os.path.relpath(full, SERVER_DIR))
    return name


def git_run(args, timeout=300):
    try:
        return subprocess.run(args, capture_output=True, text=True, timeout=timeout)
    except Exception as exc:  # noqa: BLE001
        return subprocess.CompletedProcess(args, 1, "", str(exc))


def push_backup(name):
    """Push a backup zip into the backups/ folder of the GitHub repo."""
    try:
        if not os.path.isdir(os.path.join(PUSH_REPO, ".git")):
            remote = git_run(["git", "-C", ROOT, "remote", "get-url", "origin"]).stdout.strip()
            if not remote:
                return False, "нет remote origin"
            result = git_run(["git", "clone", "-q", remote, PUSH_REPO])
            if result.returncode:
                return False, result.stderr[:200]
            git_run(["git", "-C", PUSH_REPO, "config", "user.name", "Codespace Backup"])
            git_run(["git", "-C", PUSH_REPO, "config", "user.email", "backup@codespaces.local"])
        for args in (["fetch", "origin", "master"], ["reset", "--hard", "origin/master"]):
            result = git_run(["git", "-C", PUSH_REPO] + args)
            if result.returncode:
                return False, result.stderr[:200]
        os.makedirs(os.path.join(PUSH_REPO, "backups"), exist_ok=True)
        shutil.copy2(os.path.join(BACKUP_DIR, name), os.path.join(PUSH_REPO, "backups", name))
        git_run(["git", "-C", PUSH_REPO, "add", f"backups/{name}"])
        result = git_run(["git", "-C", PUSH_REPO, "commit", "-qm", f"Backup {name}"])
        if result.returncode:
            return False, result.stderr[:200]
        result = git_run(["git", "-C", PUSH_REPO, "push", "origin", "HEAD:master"])
        if result.returncode:
            return False, result.stderr[:200]
        return True, "загружен в GitHub: backups/" + name
    except Exception as exc:  # noqa: BLE001
        return False, str(exc)[:200]


def list_backups():
    if not os.path.isdir(BACKUP_DIR):
        return []
    files = sorted((f for f in os.listdir(BACKUP_DIR) if f.endswith(".zip")), reverse=True)
    return [(f, os.path.getsize(os.path.join(BACKUP_DIR, f))) for f in files[:8]]


def read_ram():
    value = open(RAM_FILE).read().strip() if os.path.exists(RAM_FILE) else "4G"
    return value if value.endswith("G") and value[:-1].isdigit() else "4G"


def memory_info():
    try:
        info = {}
        with open("/proc/meminfo") as fh:
            for line in fh:
                key, value = line.split(":", 1)
                info[key] = int(value.strip().split()[0])
        return info.get("MemAvailable", 0) / 1024 / 1024, info.get("MemTotal", 0) / 1024 / 1024
    except Exception:
        return 0.0, 0.0


def log_tail(count=12):
    if not os.path.exists(LOG):
        return "лог пока пуст"
    with open(LOG, encoding="utf-8", errors="replace") as fh:
        return "\n".join(fh.read().splitlines()[-count:]) or "лог пока пуст"


# ---------- actions ----------

def run_action(params):
    action = params.get("action", [""])[0]
    value = params.get("value", [""])[0].strip()

    if action == "start":
        return start_server()
    if action == "stop":
        return stop_server()
    if action == "restart":
        return restart_server()
    if action == "ram" and value in (f"{n}G" for n in range(1, 17)):
        write_text(RAM_FILE, value)
        return restart_server()
    if action == "online":
        write_prop("online-mode", "true" if value == "true" else "false")
        return restart_server()
    if action in ("maxplayers", "motd", "spawn-protection") and value:
        write_prop(action, value[:120])
        return restart_server()
    if action == "create":
        core = params.get("core", ["purpur"])[0]
        version = params.get("version", ["26.2"])[0]
        return create_server(core, version)
    if action == "delete":
        return delete_server()
    if action in ("backup", "backup_world"):
        name = make_backup("all" if action == "backup" else "world")
        if not name:
            return "Нечего бэкапить — папка server отсутствует"
        ok, status = push_backup(name)
        return (f"Бекап готов: {name} — [скачать](/download?file={quote(name)}). "
                f"GitHub: {status}")
    if action == "gamemode" and value in ("survival", "creative", "adventure", "spectator"):
        return rcon(f"gamemode {value} @a")
    if action == "difficulty" and value in ("peaceful", "easy", "normal", "hard"):
        return rcon(f"difficulty {value}")
    if action == "time" and value in ("day", "night", "noon", "midnight"):
        return rcon(f"time set {value}")
    if action == "weather" and value in ("clear", "rain", "thunder"):
        return rcon(f"weather {value}")
    if action == "list":
        return rcon("list")
    if action == "save":
        return rcon("save-all")
    if action == "say" and value:
        return rcon("say " + value[:200])
    if action == "whitelist" and value:
        return rcon("whitelist add " + value.split()[0])
    if action in ("command", "console") and value:
        return rcon(value)
    return ""


# ---------- HTML ----------

def options(values, current):
    return "".join(
        f'<option value="{html.escape(v)}"{" selected" if v == current else ""}>'
        f"{html.escape(v)}</option>" for v in values
    )


def render(message=""):
    props = read_props()
    core, version = read_config()
    online = props.get("online-mode", "true")
    is_running = server_running()
    status = "🟢 онлайн" if is_running else "🔴 выключен"
    ram = read_ram()
    available, total = memory_info()
    console_html = "\n".join(
        f'<b>&gt; {html.escape(cmd)}</b>\n{html.escape(answer)}' for cmd, answer in HISTORY
    ) or "(команд пока не было)"
    backups = "".join(
        f'<li><a href="/download?file={quote(name)}">{html.escape(name)}</a> '
        f'({size // 1024 // 1024} MB)</li>' for name, size in list_backups()
    ) or "<li>бекапов нет</li>"
    result = (f'<div class="card"><b>Результат:</b> <pre>{html.escape(message)}</pre></div>'
              if message else "")
    page = f"""<!doctype html><html lang="ru"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Управление сервером</title><style>
body{{font:14px system-ui;background:#14181f;color:#e6e6e6;margin:0;padding:24px}}
h1{{margin:0 0 4px}} h3{{margin:0 0 10px}} .card{{background:#1e2430;border:1px solid #2d3543;
border-radius:10px;padding:16px;margin:14px 0;max-width:950px}}
a{{color:#7fd1ff}} input,select,button,textarea{{font:14px;padding:7px 10px;border-radius:6px;
border:1px solid #3a4457;background:#252c3a;color:#e6e6e6}}
button{{background:#2f6fed;cursor:pointer;border-color:#2f6fed}}
button.warn{{background:#8b3030;border-color:#8b3030}} pre{{white-space:pre-wrap;word-break:break-word;
color:#9fd5a0;font-size:12px;max-height:340px;overflow:auto}}
.row{{display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin:8px 0}}
.muted{{color:#99a3b3}} .on{{color:#7ee787}} .off{{color:#ff7b72}}
.switch{{position:relative;display:inline-block;width:56px;height:30px;vertical-align:middle}}
.switch input{{opacity:0;width:0;height:0}}
.slider{{position:absolute;cursor:pointer;top:0;left:0;right:0;bottom:0;
background-color:#5a626e;transition:.2s;border-radius:30px}}
.slider:before{{position:absolute;content:"";height:22px;width:22px;left:4px;bottom:4px;
background:#fff;transition:.2s;border-radius:50%}}
.switch input:checked + .slider{{background-color:#2f6fed}}
.switch input:checked + .slider:before{{transform:translateX(26px)}}
</style></head><body>
<h1>Purpur / Minecraft — панель управления</h1>
<div class="muted"><a href="/files?path=server" target="_blank" rel="noopener">📁 Открыть проводник файлов в новой вкладке</a></div>
<div class="muted">Адрес для игроков: <b>{html.escape(PUBLIC_ADDRESS)}</b> ·
ядро: <b>{html.escape(core)} {html.escape(version)}</b> · сервер: <b>{status}</b> ·
online-mode: <b class="{'on' if online == 'true' else 'off'}">{html.escape(online)}</b> ·
ОЗУ: <b>{ram}</b> (доступно {available:.1f} из {total:.1f} ГиБ)</div>
{result}
<div class="card"><h3>Сервер</h3><div class="row">
{'<form method="get"><input type="hidden" name="action" value="stop"><button class="warn">■ Стоп — остановить сервер</button></form>' if is_running else '<form method="get"><input type="hidden" name="action" value="start"><button>▶ Старт — запустить сервер</button></form>'}
<form method="get"><input type="hidden" name="action" value="restart"><button>⟳ Перезапуск</button></form>
</div>
<form class="row" method="get"><input type="hidden" name="action" value="ram">
<label>ОЗУ для сервера <select name="value">{options([f'{n}G' for n in range(1, 17)], ram)}</select></label>
<button>Применить</button></form>
<div class="muted">Доступно {available:.1f} ГиБ из {total:.1f} ГиБ. Если задать больше доступного, сервер может не запуститься.</div>
</div>
<div class="card"><h3>online-mode</h3>
<form class="row" method="get"><input type="hidden" name="action" value="online">
<label class="switch"><input type="checkbox" name="value" value="true" {'checked' if online == 'true' else ''} onchange="this.form.submit()"><span class="slider"></span></label>
<span>{'✅ Проверка лицензии включена (online-mode=true)' if online == 'true' else '⚠ Пиратка включена (online-mode=false)'}</span>
</form><div class="muted">Переключатель сразу применяет настройку и перезапускает сервер.</div></div>
<div class="card"><h3>Создание / удаление сервера</h3>
<form class="row" method="get"><input type="hidden" name="action" value="create">
<select name="core">{options(['purpur', 'paper', 'vanilla'], core)}</select>
<select name="version">{options(versions_for(core), version)}</select>
<button onclick="return confirm('Создать новый сервер? Текущий мир будет удалён!')">Создать сервер</button></form>
<form class="row" method="get"><input type="hidden" name="action" value="delete">
<button class="warn" onclick="return confirm('Удалить сервер и мир безвозвратно?')">Удалить сервер</button></form>
</div>
<div class="card"><h3>Игроки / мир</h3>
<form class="row" method="get"><input type="hidden" name="action" value="list"><button>Список игроков онлайн</button></form>
<form class="row" method="get"><input type="hidden" name="action" value="gamemode">
<select name="value">{options(['survival','creative','adventure','spectator'], props.get('gamemode','survival'))}</select>
<button>Режим игры всем</button></form>
<form class="row" method="get"><input type="hidden" name="action" value="difficulty">
<select name="value">{options(['peaceful','easy','normal','hard'], props.get('difficulty','normal'))}</select>
<button>Сложность</button></form>
<div class="row">
<form method="get"><input type="hidden" name="action" value="time"><select name="value">{options(['day','night','noon','midnight'],'day')}</select><button>Время</button></form>
<form method="get"><input type="hidden" name="action" value="weather"><select name="value">{options(['clear','rain','thunder'],'clear')}</select><button>Погода</button></form>
<form method="get"><input type="hidden" name="action" value="save"><button>Сохранить мир</button></form>
</div></div>
<div class="card"><h3>Настройки (перезапуск)</h3>
<form class="row" method="get"><input type="hidden" name="action" value="maxplayers">
<label>Макс. игроков <input name="value" type="number" min="1" max="200" value="{html.escape(props.get('max-players','20'))}"></label><button>Применить</button></form>
<form class="row" method="get"><input type="hidden" name="action" value="motd">
<label>MOTD <input name="value" value="{html.escape(props.get('motd',''))}" size="40"></label><button>Применить</button></form>
<form class="row" method="get"><input type="hidden" name="action" value="whitelist">
<input name="value" placeholder="Ник игрока"><button>В whitelist</button></form>
</div>
<div class="card"><h3>Бекапы и скачивание мира</h3><div class="row">
<form method="get"><input type="hidden" name="action" value="backup_world"><button>Бекап мира (zip)</button></form>
<form method="get"><input type="hidden" name="action" value="backup"><button>Бекап всего сервера</button></form>
<a href="/?action=download_world"><button>Скачать мир сейчас</button></a>
</div><div class="muted">Новые бекапы автоматически загружаются в GitHub:
<b>backups/</b> в репозитории (папка .backup-git в Codespace используется для пуша).</div>
<ul>{backups}</ul></div>
<div class="card"><h3>Консоль (RCON)</h3>
<form class="row" method="get"><input type="hidden" name="action" value="console">
<input name="value" placeholder="Команда без слеша, например: list" size="50"><button>Отправить</button></form>
<pre>{console_html}</pre></div>
<div class="card"><h3>Лог сервера</h3><pre>{html.escape(log_tail())}</pre></div>
</body></html>"""
    return page


# ---------- web file explorer ----------

TEXT_EXT = (".txt", ".properties", ".yml", ".yaml", ".json", ".log", ".cfg",
            ".conf", ".sh", ".py", ".toml", ".md", ".ini", ".gitignore")


def resolve_path(rel):
    base = os.path.realpath(ROOT)
    target = os.path.realpath(os.path.join(base, rel or ""))
    if target != base and not target.startswith(base + os.sep):
        return None
    return target


def human_size(num):
    for unit in ("Б", "КБ", "МБ", "ГБ"):
        if num < 1024 or unit == "ГБ":
            return f"{num:.0f} {unit}" if unit == "Б" else f"{num:.1f} {unit}"
        num /= 1024
    return str(num)


def parse_multipart(content_type, body):
    fields = {}
    message = BytesParser(policy=policy.default).parsebytes(
        b"MIME-Version: 1.0\r\nContent-Type: " + content_type.encode() + b"\r\n\r\n" + body
    )
    for part in message.iter_parts():
        name = part.get_param("name", header="content-disposition")
        if not name:
            continue
        filename = part.get_filename()
        data = part.get_payload(decode=True) or b""
        fields.setdefault(name, []).append((filename, data))
    return fields


def first(fields, name, default=""):
    return fields.get(name, [(None, default.encode())])[0][1].decode("utf-8", "replace")


def explorer_page(rel, view=None, notice=""):
    target = resolve_path(rel)
    if target is None:
        return "<h1>Недопустимый путь</h1>"
    notice_html = (f'<div class="muted">{html.escape(notice)}</div>' if notice else "")
    file_target = resolve_path(os.path.join(rel, view)) if view else None
    if file_target and os.path.isfile(file_target):
        with open(file_target, "rb") as fh:
            content = fh.read().decode("utf-8", "replace")
        return f"""<!doctype html><html lang="ru"><head><meta charset="utf-8">
<title>{html.escape(view)} — проводник</title><style>
body{{font:14px system-ui;background:#14181f;color:#e6e6e6;margin:0;padding:20px}}
textarea{{width:100%;height:65vh;background:#1e2430;color:#e6e6e6;border:1px solid #3a4457;
border-radius:6px;padding:10px;font:13px monospace;box-sizing:border-box}}
button,a{{font:14px;padding:7px 12px;border-radius:6px;background:#2f6fed;color:#fff;
border:0;cursor:pointer;text-decoration:none}} a{{background:#3a4457}}
</style></head><body>
<h2>Редактирование: {html.escape(view)}</h2>
<a href="/files?path={quote(rel)}">← Назад к папке</a> {notice_html}
<form method="post" action="/files/save" style="margin:12px 0">
<input type="hidden" name="path" value="{html.escape(rel)}">
<input type="hidden" name="name" value="{html.escape(view)}">
<textarea name="content">{html.escape(content)}</textarea><br>
<button type="submit">💾 Сохранить</button></form></body></html>"""
    if not os.path.isdir(target):
        return "<h1>Папка не найдена</h1>"
    entries = []
    for name in sorted(os.listdir(target)):
        full = os.path.join(target, name)
        is_dir = os.path.isdir(full)
        child = os.path.join(rel, name).replace("\\", "/")
        href = f"/files?path={quote(child)}" if is_dir else f"/files?path={quote(rel)}&view={quote(name)}"
        size = human_size(os.path.getsize(full)) if os.path.isfile(full) else "—"
        icon = "📁" if is_dir else ("📝" if name.lower().endswith(TEXT_EXT) else "📦")
        entries.append(
            f'<tr><td>{icon} <a href="{href}">{html.escape(name)}</a></td>'
            f'<td class="muted">{size}</td><td>'
            f'<a href="/files/raw?path={quote(child)}">⬇</a> '
            f'<form style="display:inline" method="post" action="/files/delete" '
            f'onsubmit="return confirm(\'Удалить {html.escape(name)}?\')">'
            f'<input type="hidden" name="path" value="{html.escape(rel)}">'
            f'<input type="hidden" name="name" value="{html.escape(name)}">'
            f'<button class="warn" type="submit">✕</button></form></td></tr>'
        )
    parent = os.path.dirname(rel).replace("\\", "/")
    return f"""<!doctype html><html lang="ru"><head><meta charset="utf-8">
<title>Проводник сервера</title><style>
body{{font:14px system-ui;background:#14181f;color:#e6e6e6;margin:0;padding:20px}}
a{{color:#7fd1ff;text-decoration:none}} table{{border-collapse:collapse;width:100%;max-width:1000px}}
td{{padding:6px 8px;border-bottom:1px solid #2d3543}} .muted{{color:#99a3b3;font-size:12px}}
button,a.btn{{font:13px;padding:5px 10px;border:0;border-radius:6px;background:#2f6fed;color:#fff;cursor:pointer}}
a.btn{{background:#3a4457;display:inline-block}} button.warn{{background:#8b3030}}
input{{font:14px;padding:6px;background:#252c3a;color:#e6e6e6;border:1px solid #3a4457;border-radius:6px}}
form{{display:inline-block;margin:6px 8px 6px 0}}
</style></head><body>
<h2>📁 Проводник сервера</h2>
<a class="btn" href="/">← Панель управления</a>
<a class="btn" href="/files?path={quote(parent)}">↑ Вверх</a>
<div class="muted">Путь: /{html.escape(rel)}</div>{notice_html}
<form method="post" action="/files/upload" enctype="multipart/form-data">
<input type="hidden" name="path" value="{html.escape(rel)}">
<input type="file" name="file" multiple><button type="submit">⬆ Загрузить</button></form>
<form method="post" action="/files/mkdir">
<input type="hidden" name="path" value="{html.escape(rel)}">
<input name="name" placeholder="Имя папки"><button type="submit">＋ Папка</button></form>
<table>{''.join(entries) or '<tr><td>Папка пуста</td></tr>'}</table>
</body></html>"""


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        parsed = urlparse(self.path)
        params = parse_qs(parsed.query, keep_blank_values=True)
        if parsed.path in ("/files", "/explorer"):
            rel = params.get("path", ["server"])[0]
            view = params.get("view", [None])[0]
            notice = params.get("msg", [""])[0]
            body = explorer_page(rel, view, notice).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if parsed.path == "/files/raw":
            rel = params.get("path", [""])[0]
            target = resolve_path(rel)
            if target and os.path.isfile(target):
                with open(target, "rb") as fh:
                    body = fh.read()
                self.send_response(200)
                self.send_header("Content-Type", "application/octet-stream")
                self.send_header("Content-Disposition",
                                 f'attachment; filename="{html.escape(os.path.basename(target))}"')
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            else:
                self.send_error(404, "file not found")
            return
        if parsed.path == "/download":
            name = params.get("file", [""])[0]
            path = os.path.join(BACKUP_DIR, os.path.basename(name))
            if name and os.path.basename(name) == name and os.path.isfile(path):
                with open(path, "rb") as fh:
                    body = fh.read()
                self.send_response(200)
                self.send_header("Content-Type", "application/zip")
                self.send_header("Content-Disposition",
                                 f'attachment; filename="{html.escape(name)}"')
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            else:
                self.send_error(404, "backup not found")
            return
        if params.get("action", [""])[0] == "download_world":
            name = make_backup("world")
            if name:
                push_backup(name)
                self.send_response(302)
                self.send_header("Location", "/download?file=" + quote(name))
                self.end_headers()
                return
        global LAST_MESSAGE
        if "action" in params:
            LAST_MESSAGE = run_action(params)
            self.send_response(302)
            self.send_header("Location", "/")
            self.end_headers()
            return
        message, LAST_MESSAGE = LAST_MESSAGE, ""
        body = render(message).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        parsed = urlparse(self.path)
        try:
            length = int(self.headers.get("Content-Length", "0"))
            body = self.rfile.read(length)
            fields = parse_multipart(self.headers.get("Content-Type", ""), body)
            rel = first(fields, "path", "server")
            target = resolve_path(rel)
            notice = "Готово"
            if parsed.path == "/files/upload" and target and os.path.isdir(target):
                count = 0
                for filename, data in fields.get("file", []):
                    if not filename:
                        continue
                    safe = os.path.basename(filename)
                    with open(os.path.join(target, safe), "wb") as fh:
                        fh.write(data)
                    count += 1
                notice = f"Загружено файлов: {count}"
            elif parsed.path == "/files/mkdir" and target and os.path.isdir(target):
                name = os.path.basename(first(fields, "name"))
                if name:
                    os.makedirs(os.path.join(target, name), exist_ok=True)
                    notice = f"Папка создана: {name}"
            elif parsed.path == "/files/save" and target:
                child = resolve_path(os.path.join(rel, os.path.basename(first(fields, "name"))))
                if child and os.path.isfile(child):
                    with open(child, "w", encoding="utf-8") as fh:
                        fh.write(first(fields, "content"))
                    notice = "Файл сохранён"
            elif parsed.path == "/files/delete" and target and os.path.isdir(target):
                name = os.path.basename(first(fields, "name"))
                child = resolve_path(os.path.join(rel, name))
                # Never allow deleting the current folder itself, its parent,
                # or the top-level server/backups folders.
                unsafe = (
                    not name or name in (".", "..", "server", "backups", ".backup-git", ".git")
                    or not child or child == ROOT or child == target
                    or os.path.commonpath([target, child]) != target
                )
                if unsafe:
                    notice = "Удаление запрещено для этой папки"
                elif os.path.isfile(child):
                    os.remove(child)
                    notice = "Файл удалён"
                elif os.path.isdir(child):
                    shutil.rmtree(child)
                    notice = "Папка удалена"
        except Exception as exc:  # noqa: BLE001
            notice = f"Ошибка: {exc}"
        self.send_response(302)
        self.send_header("Location", "/files?path=" + quote(rel) + "&msg=" + quote(notice))
        self.end_headers()

    def log_message(self, fmt, *args):
        pass


if __name__ == "__main__":
    if "--prepare" in sys.argv:
        prepared = prepare()
        print("Prepared:", prepared)
    else:
        ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()

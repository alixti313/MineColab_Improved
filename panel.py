#!/usr/bin/env python3
"""Minimal web control panel for the Purpur server inside GitHub Codespaces.

Pure standard library. Sends commands over RCON and edits server.properties.
Run:  python3 panel.py     (then open the Codespaces forwarded port 5000)
"""
import html
import os
import socket
import struct
import subprocess
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

ROOT = os.path.dirname(os.path.abspath(__file__))
SERVER_DIR = os.path.join(ROOT, "server")
PROPS = os.path.join(SERVER_DIR, "server.properties")
LOG = os.path.join(SERVER_DIR, "logs", "latest.log")
PORT = 5000
PUBLIC_ADDRESS = "stalling-forth.tun.ply.gg"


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
    found = False
    if os.path.exists(PROPS):
        with open(PROPS, encoding="utf-8", errors="replace") as fh:
            lines = fh.read().splitlines()
    for i, line in enumerate(lines):
        if line.strip().startswith(key + "="):
            lines[i] = f"{key}={value}"
            found = True
            break
    if not found:
        lines.append(f"{key}={value}")
    with open(PROPS, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")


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
            return data[8:4 + length].rstrip(b"\0").decode(errors="replace") or "OK"
        return "OK"
    except Exception as exc:  # noqa: BLE001 - panel must never crash on bad input
        return f"Ошибка RCON: {exc}"


def restart_server():
    subprocess.Popen(
        "screen -S mc -X quit 2>/dev/null; screen -S mc -dm bash start.sh",
        shell=True,
    )
    return "Сервер перезапускается…"


def stop_server():
    subprocess.Popen("screen -S mc -X quit 2>/dev/null", shell=True)
    return "Сервер остановлен"


def log_tail(count=14):
    if not os.path.exists(LOG):
        return "лог пока пуст"
    with open(LOG, encoding="utf-8", errors="replace") as fh:
        lines = fh.read().splitlines()
    return "\n".join(lines[-count:]) or "лог пока пуст"


def run_action(params):
    action = params.get("action", [""])[0]
    value = params.get("value", [""])[0].strip()
    if action == "gamemode" and value in ("survival", "creative", "adventure", "spectator"):
        return rcon(f"gamemode {value} @a")
    if action == "difficulty" and value in ("peaceful", "easy", "normal", "hard"):
        return rcon(f"difficulty {value}")
    if action == "time" and value in ("day", "night", "noon", "midnight"):
        return rcon(f"time set {value}")
    if action == "weather" and value in ("clear", "rain", "thunder"):
        return rcon(f"weather {value}")
    if action == "say" and value:
        return rcon("say " + value[:200])
    if action == "whitelist" and value:
        return rcon("whitelist add " + value.split()[0])
    if action == "command" and value:
        return rcon(value)
    if action == "list":
        return rcon("list")
    if action == "save":
        return rcon("save-all")
    if action in ("maxplayers", "motd", "spawn-protection") and value:
        write_prop(action, value[:120])
        return restart_server()
    if action == "restart":
        return restart_server()
    if action == "stop":
        return stop_server()
    return ""


def render(message=""):
    props = read_props()
    proc = subprocess.run(["pgrep", "-c", "java"], capture_output=True, text=True)
    running = proc.stdout.strip() not in ("", "0")
    status = "🟢 онлайн" if running else "🔴 выключен"
    options = lambda vals, current: "".join(
        f'<option value="{v}"{" selected" if v == current else ""}>{v}</option>' for v in vals
    )
    page = f"""<!doctype html><html lang="ru"><head><meta charset="utf-8">
<title>Управление сервером</title><style>
body{{font:14px system-ui;background:#14181f;color:#e6e6e6;margin:0;padding:24px}}
h1{{margin:0 0 4px}} .card{{background:#1e2430;border:1px solid #2d3543;border-radius:10px;padding:16px;margin:14px 0;max-width:900px}}
a{{color:#7fd1ff}} input,select,button{{font:14px;padding:7px 10px;border-radius:6px;border:1px solid #3a4457;background:#252c3a;color:#e6e6e6}}
button{{background:#2f6fed;cursor:pointer;border-color:#2f6fed}} pre{{white-space:pre-wrap;word-break:break-word;color:#9fd5a0;font-size:12px}}
.row{{display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin:8px 0}} .muted{{color:#99a3b3}}
</style></head><body>
<h1>Purpur 26.2 — панель управления</h1><div class="muted">Адрес для игроков: <b>{html.escape(PUBLIC_ADDRESS)}</b> · Сервер: <b>{status}</b></div>
{message}
<div class="card"><h3>Игроки / мир</h3>
<form class="row" method="get"><input type="hidden" name="action" value="list"><button>Список игроков онлайн</button></form>
<form class="row" method="get"><input type="hidden" name="action" value="gamemode">
<select name="value">{options(['survival','creative','adventure','spectator'], props.get('gamemode','survival'))}</select>
<button>Сменить режим всем</button></form>
<form class="row" method="get"><input type="hidden" name="action" value="difficulty">
<select name="value">{options(['peaceful','easy','normal','hard'], props.get('difficulty','normal'))}</select>
<button>Сложность</button></form>
<div class="row"><form method="get"><input type="hidden" name="action" value="time"><select name="value"><option>day</option><option>night</option><option>noon</option><option>midnight</option></select><button>Время</button></form>
<form method="get"><input type="hidden" name="action" value="weather"><select name="value"><option>clear</option><option>rain</option><option>thunder</option></select><button>Погода</button></form></div>
</div>
<div class="card"><h3>Настройки (нужен перезапуск)</h3>
<form class="row" method="get"><input type="hidden" name="action" value="maxplayers">
<label>Макс. игроков <input name="value" type="number" min="1" max="200" value="{html.escape(props.get('max-players','20'))}"></label><button>Применить</button></form>
<form class="row" method="get"><input type="hidden" name="action" value="motd">
<label>MOTD <input name="value" value="{html.escape(props.get('motd',''))}" size="44"></label><button>Применить</button></form>
</div>
<div class="card"><h3>Сообщения / whitelist</h3>
<form class="row" method="get"><input type="hidden" name="action" value="say"><input name="value" placeholder="Сообщение в чат" size="40"><button>Отправить</button></form>
<form class="row" method="get"><input type="hidden" name="action" value="whitelist"><input name="value" placeholder="Ник игрока"><button>В whitelist</button></form>
<form class="row" method="get"><input type="hidden" name="action" value="command"><input name="value" placeholder="/команда (без слеша)" size="40"><button>Выполнить</button></form>
</div>
<div class="card"><h3>Управление</h3><div class="row">
<form method="get"><input type="hidden" name="action" value="save"><button>Сохранить мир</button></form>
<form method="get"><input type="hidden" name="action" value="restart"><button>Перезапустить</button></form>
<form method="get"><input type="hidden" name="action" value="stop"><button>Остановить</button></form>
</div></div>
<div class="card"><h3>Последние строки лога</h3><pre>{html.escape(log_tail())}</pre></div>
</body></html>"""
    return page


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        parsed = urlparse(self.path)
        params = parse_qs(parsed.query)
        message = ""
        if "action" in params:
            result = run_action(params)
            if result:
                message = f'<div class="card"><b>Результат:</b> <pre>{html.escape(result)}</pre></div>'
        body = render(message).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt, *args):
        pass


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()

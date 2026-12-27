"""Единый CLI для управления интерфейсами, сервером и playit.gg.

Примеры:
  python3 -m core.cli setup
  python3 -m core.cli ui
  python3 -m core.cli start-server --ram 4096
  python3 -m core.cli playit setup
  python3 -m core.cli wake
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

from . import config, java, playit, server


def _run_background(name: str, cmd: list[str], log_path: Path) -> int | None:
    run_dir = config.DATA_DIR / "run"
    run_dir.mkdir(parents=True, exist_ok=True)
    pid_file = run_dir / f"{name}.pid"
    if pid_file.is_file():
        try:
            pid = int(pid_file.read_text(encoding="utf-8").strip())
            os.kill(pid, 0)
            print(f"[ UI ] {name} уже запущен (PID {pid})")
            return pid
        except (OSError, ValueError):
            pid_file.unlink(missing_ok=True)

    log_path.parent.mkdir(parents=True, exist_ok=True)
    with open(log_path, "ab") as logf:
        proc = subprocess.Popen(
            cmd, stdin=subprocess.DEVNULL, stdout=logf, stderr=subprocess.STDOUT,
            start_new_session=True, cwd=str(config.REPO_ROOT),
        )
    pid_file.write_text(str(proc.pid), encoding="utf-8")
    print(f"[ UI ] {name} запущен (PID {proc.pid}), лог: {config.format_path(log_path)}")
    return proc.pid


def _stop_background(name: str) -> None:
    pid_file = config.DATA_DIR / "run" / f"{name}.pid"
    if not pid_file.is_file():
        return
    try:
        pid = int(pid_file.read_text(encoding="utf-8").strip())
        os.kill(pid, 15)
    except (OSError, ValueError):
        pass
    pid_file.unlink(missing_ok=True)


def cmd_setup(_args: argparse.Namespace) -> None:
    config.ensure_dirs()
    print(f"[ SETUP ] Директория данных: {config.DATA_DIR}")
    print(f"[ SETUP ] Доступная ОЗУ: ~{config.total_ram_mb()} МБ; рекомендуемый heap: {config.detect_ram_mb()} МБ")
    try:
        paths = playit.install()
        print(f"[ SETUP ] playit-cli: {paths['playit']}")
        print(f"[ SETUP ] playitd:    {paths['playitd']}")
    except Exception as exc:
        print(f"[ SETUP ] Предупреждение: playit не установлен: {exc}", file=sys.stderr)
    for major in (17, 21):
        try:
            jbin = java.java_binary(major, auto_install=False)
            print(f"[ SETUP ] Java {major}: {jbin}")
        except ValueError:
            pass
    print("[ SETUP ] Готово.")


def cmd_ui(_args: argparse.Namespace) -> None:
    config.ensure_dirs()
    py = sys.executable
    _run_background(
        "streamlit",
        [py, "-m", "streamlit", "run", "streamlit-app/app.py",
         "--server.address", "0.0.0.0", "--server.port", "8501",
         "--server.maxUploadSize", os.environ.get("STREAMLIT_MAX_UPLOAD_MB", "20"),
         "--server.headless", "true", "--browser.gatherUsageStats", "false"],
        config.LOGS_DIR / "streamlit.log",
    )
    _run_background(
        "jupyter",
        [py, "-m", "jupyter", "lab", "--no-browser", "--ip=0.0.0.0", "--port=8888",
         "--ServerApp.token=", "--ServerApp.password=", "--ServerApp.allow_origin=*"],
        config.LOGS_DIR / "jupyter.log",
    )
    print("[ UI ] Порты Codespaces: 8501 (Streamlit), 8888 (Jupyter)")


def cmd_start_server(args: argparse.Namespace) -> None:
    names = server.list_servers()
    name = args.server
    if not name:
        if not names:
            print("[ SERVER ] Серверов нет. Создайте его в Streamlit (8501) или Notebook (8888).")
            return
        if len(names) == 1:
            name = names[0]
        else:
            print("Доступные серверы:")
            for i, n in enumerate(names, 1):
                print(f"  {i}) {n}")
            choice = input(f"Выберите сервер [1-{len(names)}]: ").strip()
            if not choice.isdigit() or not (1 <= int(choice) <= len(names)):
                print("[ SERVER ] Отменено.")
                return
            name = names[int(choice) - 1]
    ram = args.ram
    if ram is None and os.isatty(sys.stdin.fileno()):
        default = config.get_ram_mb(name)
        answer = input(
            f"Выделить ОЗУ серверу '{name}' в МБ [{default}, всего ~{config.total_ram_mb()} МБ]: "
        ).strip()
        ram = int(answer) if answer.isdigit() else default
    result = server.start_server(name, ram_mb=ram, start_tunnel=not getattr(args, "no_tunnel", False))
    print(f"[ SERVER ] {name}: {result}")
    warning = config.ram_warning(result["ram_mb"])
    if warning:
        print(f"[ WARNING ] {warning}", file=sys.stderr)


def cmd_stop_server(args: argparse.Namespace) -> None:
    names = [args.server] if args.server else server.list_servers()
    for name in names:
        if server.is_running(name):
            print(f"[ SERVER ] Остановка {name} ...")
            server.stop_server(name)
        else:
            print(f"[ SERVER ] {name} уже остановлен")


def cmd_console(args: argparse.Namespace) -> None:
    name = args.server or (server.list_servers() or [None])[0]
    if not name:
        print("[ CONSOLE ] Нет серверов")
        return
    if server._has_screen():
        os.execvp("screen", ["screen", "-r", server.screen_session(name)])
    print("[ CONSOLE ] Интерактивная консоль требует screen (apt install screen)")


def cmd_playit(args: argparse.Namespace) -> None:
    action = args.action
    if action == "install":
        print(playit.install(force=args.force))
    elif action == "setup":
        playit.start_daemon()
        cli_path = config.BIN_DIR / "playit"
        subprocess.run([str(cli_path), "--socket-path", str(config.PLAYIT_SOCKET), "setup"], check=False)
    elif action == "claim":
        code, url = playit.claim_start()
        (config.REPO_ROOT / "playit_claim").write_text(
            f"URL: {url}\nCODE: {code}\n", encoding="utf-8"
        )
        print(f"[ PLAYIT ] Откройте в браузере: {url}")
        print(f"[ PLAYIT ] Код привязки: {code}")
        print(f"[ PLAYIT ] После подтверждения выполните: python3 -m core.cli playit exchange {code}")
    elif action == "exchange":
        if not args.code:
            raise SystemExit("Укажите код привязки: playit exchange <code>")
        playit.claim_exchange(args.code)
        print("[ PLAYIT ] Секрет сохранён, демон перезапущен.")
        print(playit.status())
    elif action == "import":
        if not args.code:
            raise SystemExit("Укажите secret key: playit import <secret_key>")
        playit.save_secret(args.code)
        print("[ PLAYIT ] Секрет импортирован.")
        print(playit.status())
    elif action == "status":
        print(playit.status())
        print(f"[ PLAYIT ] Дашборд и адрес туннеля: {playit.dashboard_url()}")
    elif action == "logs":
        print(playit.logs())
    elif action == "start":
        playit.start_daemon()
        print(playit.status())
    elif action == "stop":
        playit.stop_daemon()
        print("[ PLAYIT ] Демон остановлен")
    elif action == "reset":
        playit.reset_secret()
        print("[ PLAYIT ] Секрет сброшен, выполните setup заново")


def cmd_status(_args: argparse.Namespace) -> None:
    print(f"Данные:       {config.DATA_DIR}")
    print(f"ОЗУ всего:    ~{config.total_ram_mb()} МБ (рекомендуемый heap {config.detect_ram_mb()} МБ)")
    print(f"Java:         {', '.join(f'{m}' for m in java.installed_javas()) or 'не установлена'}")
    print(f"playit секрет: {'есть' if playit.has_secret() else 'нет'}")
    print(f"playit демон:  {'работает' if playit.daemon_running() else 'остановлен'}")
    print("Серверы:")
    for name in server.list_servers():
        cfg = config.load_colabconfig(name)
        print(f"  - {name}: {'ONLINE' if server.is_running(name) else 'OFFLINE'}, "
              f"{cfg.get('server_type')} {cfg.get('server_version')}, "
              f"RAM {config.get_ram_mb(name)} МБ, tunnel {cfg.get('tunnel_service')}")


def cmd_wake(args: argparse.Namespace) -> None:
    """Быстрый неинтерактивный запуск после выхода Codespace из спящего режима."""
    config.ensure_dirs()
    cmd_ui(args)
    if not args.with_server:
        return
    names = [args.server] if args.server else server.list_servers()
    for name in names:
        ram = args.ram if args.ram is not None else config.get_ram_mb(name)
        try:
            res = server.start_server(name, ram_mb=ram, start_tunnel=True)
            print(f"[ WAKE ] {name}: {res}")
        except Exception as exc:
            print(f"[ WAKE ] Ошибка запуска {name}: {exc}", file=sys.stderr)


def cmd_set_icon(args: argparse.Namespace) -> None:
    name = args.server or (server.list_servers() or [None])[0]
    if not name:
        raise SystemExit("Нет серверов. Сначала создайте сервер.")
    out = server.set_server_icon(name, args.image_path)
    print(f"[ ICON ] Иконка сохранена: {out} (PNG 64x64)")


def cmd_import_world(args: argparse.Namespace) -> None:
    name = args.server or (server.list_servers() or [None])[0]
    if not name:
        raise SystemExit("Нет серверов. Сначала создайте сервер.")
    if server.is_running(name):
        raise SystemExit("Сначала остановите сервер: ./scripts/stop-server.sh")
    target = server.import_world_from_zip(name, args.zip_path)
    print(f"[ WORLD ] Мир импортирован: {target}; level-name={server.read_properties(name).get('level-name', 'world')}")


def cmd_backup(args: argparse.Namespace) -> None:
    names = [args.server] if args.server else server.list_servers()
    for name in names:
        out = server.backup_server(name, args.label or "")
        print(f"[ BACKUP ] {config.format_path(out)}")


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="python3 -m core.cli", description="MineColab Improved (Codespaces)")
    sub = p.add_subparsers(dest="command", required=True)

    sub.add_parser("setup", help="Подготовка директорий и бинарников")
    sub.add_parser("ui", help="Запуск Streamlit (8501) и Jupyter (8888) в фоне")
    sub.add_parser("status", help="Сводка состояния")

    ps = sub.add_parser("start-server", help="Запуск Minecraft-сервера")
    ps.add_argument("server", nargs="?", default=None)
    ps.add_argument("--ram", type=int, default=None, help="ОЗУ в МБ (или MINECRAFT_RAM_MB)")
    ps.add_argument("--no-tunnel", action="store_true")

    pst = sub.add_parser("stop-server", help="Остановка серверов")
    pst.add_argument("server", nargs="?", default=None)

    pc = sub.add_parser("console", help="Подключение к консоли сервера (screen -r)")
    pc.add_argument("server", nargs="?", default=None)

    pp = sub.add_parser("playit", help="Управление туннелем playit.gg")
    pp.add_argument("action", choices=["install", "setup", "claim", "exchange", "import", "status", "logs", "start", "stop", "reset"])
    pp.add_argument("code", nargs="?", default=None, help="claim-код или secret key")
    pp.add_argument("--force", action="store_true")

    pw = sub.add_parser("wake", help="Перезапуск UI (и опционально сервера) после сна Codespace")
    pw.add_argument("server", nargs="?", default=None)
    pw.add_argument("--ram", type=int, default=None)
    pw.add_argument("--with-server", action="store_true")

    pb = sub.add_parser("backup", help="ZIP-бэкап сервера в Minecraft-server/backups")
    pb.add_argument("server", nargs="?", default=None)
    pb.add_argument("--label", default="")

    pi = sub.add_parser("import-world", help="Импорт мира из локального ZIP (без лимита загрузки)")
    pi.add_argument("zip_path", help="Путь к .zip внутри Codespace")
    pi.add_argument("server", nargs="?", default=None)

    pc = sub.add_parser("set-icon", help="Установить иконку сервера (PNG/JPG -> PNG 64x64)")
    pc.add_argument("image_path", help="Путь к изображению внутри Codespace")
    pc.add_argument("server", nargs="?", default=None)
    return p


def _load_local_env() -> None:
    """Подхватывает локальные переменные из ./Minecraft-server/.env (не коммитится)."""
    env_file = config.DATA_DIR / ".env"
    if not env_file.is_file():
        return
    for line in env_file.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def main() -> None:
    _load_local_env()
    args = build_parser().parse_args()
    handlers = {
        "setup": cmd_setup,
        "ui": cmd_ui,
        "status": cmd_status,
        "start-server": cmd_start_server,
        "stop-server": cmd_stop_server,
        "console": cmd_console,
        "playit": cmd_playit,
        "wake": cmd_wake,
        "backup": cmd_backup,
        "import-world": cmd_import_world,
        "set-icon": cmd_set_icon,
    }
    handlers[args.command](args)


if __name__ == "__main__":
    main()

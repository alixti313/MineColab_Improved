"""Бэкенд Streamlit-интерфейса MineColab Improved (Codespaces).

Сохраняет исходные имена функций и интерфейс приложения, но использует
локальную постоянную директорию ./Minecraft-server и общее ядро core.
"""
from __future__ import annotations

import os
import shutil
import sys
import time
from pathlib import Path
from zipfile import ZipFile

import streamlit as st

ROOT = Path(__file__).resolve().parent.parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core import config, java, playit, server as core_server

# Пути, совместимые с оригинальными именами переменных
path = str(config.DATA_DIR)
drive_path = config.DATA_DIR
SERVERCONFIG = config.SERVERCONFIG
USER = config.USER
LOGS_DIR = config.LOGS_DIR
BACKUPS_DIR = config.BACKUPS_DIR


def COLABCONFIG(server_name: str) -> str:
    return str(config.colabconfig_path(server_name))


def COLABCONFIG_LOAD(server_name: str) -> dict:
    cfg = config.load_colabconfig(server_name)
    if cfg.get("server_type") is False:
        ERROR("Проверьте, не удалён ли файл colabconfig.txt сервера.")
        return {"server_type": False}
    return cfg


def current_user() -> str | None:
    return st.session_state.get("username")


def require_auth() -> tuple[str, dict]:
    """Автоматический вход владельца в Codespaces: без регистрации и токена."""
    name = config.ensure_owner()
    st.session_state["username"] = name
    return name, config.load_user()


def starting(server_name: str) -> None:
    if st.session_state["Starting"][server_name][1]:
        st.session_state["Starting"][server_name] = ["▶ Start", False]
    else:
        st.session_state["Starting"][server_name] = ["🛑 Stop", True]


def booleen(value: str | bool) -> bool:
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() == "true"


def ONLINE(server_name: str, player: bool = False, status: bool = False):
    if player:
        return 0
    if status:
        return "Online" if core_server.is_running(server_name) else "Offline"
    return core_server.is_running(server_name)


def LOG(*args, icon: str = "ℹ️") -> None:
    text = " ".join(str(a) for a in args)
    st.toast("[ LOG ] " + text, icon=icon)


def ERROR(*args, icon: str = "🚨") -> None:
    text = " ".join(str(a) for a in args)
    st.toast("[ ERROR ] " + text, icon=icon)


def BUTTON(*args, key=None, **kwargs):
    if key is None:
        raise ValueError("Must pass key")
    if key not in st.session_state:
        st.session_state[key] = False
    if "type" not in kwargs:
        kwargs["type"] = "primary" if st.session_state[key] else "secondary"
    if st.button(*args, **kwargs):
        st.session_state[key] = not st.session_state[key]
        st.rerun()
    return st.session_state[key]


def MKDIR(directory: str | Path) -> None:
    try:
        Path(directory).mkdir(parents=True, exist_ok=True)
    except OSError:
        ERROR(f"Не удалось создать каталог {directory}")


def GET(url: str):
    import requests
    try:
        resp = requests.get(url, timeout=30,
                            headers={"User-Agent": "MineColab-Codespaces/1.0"})
        if resp.status_code == 200:
            return resp
        ERROR(f"HTTP {resp.status_code} для {url}")
    except requests.RequestException as exc:
        ERROR(f"Ошибка сети: {exc}")
    return None


def DOWNLOAD_FILE(content: bytes, url: str, folder: str | Path, file_name: str) -> Path:
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    dest = folder / file_name
    if dest.exists():
        ERROR(f"Файл {file_name} уже существует.")
        return dest
    data = content
    if url:
        resp = GET(url)
        if resp is None:
            raise RuntimeError(f"Не удалось скачать {url}")
        data = resp.content
    dest.write_bytes(data)
    return dest


def PROGRESS() -> None:
    bar = st.progress(0, text=" Completing...")
    for i in range(10):
        time.sleep(0.05)
        bar.progress((i + 1) * 10, text=" Completing...")
    time.sleep(0.2)
    bar.empty()
    LOG("Completed", icon="✅")


def ram_limit_info() -> tuple[int, int]:
    """Возвращает (рекомендуемый heap МБ, всего ОЗУ МБ)."""
    return config.detect_ram_mb(), config.total_ram_mb()


def ram_selector(key: str = "ram_mb", default: int | None = None):
    recommended, total = ram_limit_info()
    value = int(default or recommended)
    return st.number_input(
        f"ОЗУ для сервера (МБ) — доступно ~{total} МБ",
        min_value=512, max_value=min(32768, max(8192, total * 2)),
        value=min(value, min(32768, max(8192, total * 2))), step=256, key=key,
        help="Рекомендуется выделять не более 50% ОЗУ Codespace. Также можно задать MINECRAFT_RAM_MB.",
    )


def SET_SERVERCONFIG(tunnel_service: str, server_name: str, ram_mb: int | None = None) -> dict:
    """Обновляет serverconfig.txt (без Fragment, чтобы widgets не терялись)."""
    cfg = config.load_serverconfig()
    if server_name and server_name not in cfg["server_list"]:
        cfg["server_list"].append(server_name)
    cfg["tunnel_service"] = tunnel_service
    if ram_mb:
        cfg["ram_mb"] = int(ram_mb)
    config.save_serverconfig(cfg)
    LOG("Configuring serverconfig.txt and colabconfig.txt")
    return cfg


def SERVERSJAR(server_type: str, version: str = "", all: bool = False, jar: bool = False):
    """Список версий или URL JAR (совместимо с оригинальной сигнатурой)."""
    if all:
        return core_server.server_versions(server_type)
    if jar and version:
        return core_server.download_jar_url(server_type, version)
    ERROR("Wrong given arguments")
    return None


def Install_server(server_name: str, server_type: str, version: str,
                   tunnel_service: str = "playit", ram_mb: int | None = None) -> dict:
    return core_server.install_server(server_name, server_type, version, tunnel_service, ram_mb)


def Delete_server(server_name: str, software: bool = False, reserve: list | None = None) -> None:
    LOG(f"Удаление сервера {server_name} ...")
    core_server.delete_server(server_name)
    PROGRESS()


def Server_Properties(server_properties, server_name: str, Slots, Gamemode, Difficulty, Cracked,
                      PVP, Command_block, Fly, Villagers, Animals, Monsters, Whitelist,
                      Nether, Force_gamemode, Spawn_protection, Resource_pack_required,
                      Resource_pack, Resource_pack_prompt) -> None:
    LOG("Changing server.properties")
    props = core_server.read_properties(server_name)
    if Resource_pack and ("https" in Resource_pack or "http" in Resource_pack):
        props["resource-pack"] = Resource_pack
    elif Resource_pack:
        ERROR("Укажите корректный http(s)-адрес ресурспака")
    props["resource-pack-prompt"] = str(Resource_pack_prompt)
    props["max-players"] = str(Slots)
    props["spawn-protection"] = str(Spawn_protection)
    props["gamemode"] = Gamemode
    props["difficulty"] = Difficulty
    for key, value in {
        "pvp": PVP, "enable-command-block": Command_block, "allow-flight": Fly,
        "spawn-animals": Animals, "spawn-monsters": Monsters, "white-list": Whitelist,
        "spawn-npcs": Villagers, "allow-nether": Nether,
        "force-gamemode": Force_gamemode, "online-mode": "false" if Cracked else "true",
        "require-resource-pack": Resource_pack_required,
    }.items():
        props[key] = str(value).lower()
    core_server.write_properties(server_name, props)
    PROGRESS()


def MAP(server_name: str, seed_map: str, world_list: list, world: str,
        content: bytes | None, file_name: str) -> None:
    """Задаёт seed мира или распаковывает загруженный ZIP с миром."""
    sdir = config.server_dir(server_name)
    props = core_server.read_properties(server_name)
    if seed_map:
        props["level-seed"] = str(seed_map)
        core_server.write_properties(server_name, props)
        for folder in world_list:
            target = sdir / folder
            if target.is_dir():
                shutil.rmtree(target)
        PROGRESS()
        return
    if content is None:
        ERROR("Загрузите ZIP-архив мира")
        return
    tmp = config.DATA_DIR / "tmp" / file_name
    tmp.parent.mkdir(parents=True, exist_ok=True)
    tmp.write_bytes(content)
    extract_to = config.DATA_DIR / "tmp" / ("world_" + Path(file_name).stem)
    extract_to.mkdir(parents=True, exist_ok=True)
    with ZipFile(tmp) as zf:
        zf.extractall(extract_to)
    entries = sorted(p for p in extract_to.iterdir() if p.name not in ("__MACOSX",))
    if not entries:
        ERROR("В архиве не найден файл мира")
        return
    target_world = sdir / world
    dirs = [p for p in entries if p.is_dir()]
    # Основная папка мира — та, где лежит level.dat (или первая папка в архиве)
    main = next((p for p in dirs if (p / "level.dat").is_file()), None) or (dirs[0] if dirs else None)

    if main is None:
        # Архив содержит файлы мира сразу в корне (level.dat, region/ и т.д.)
        if target_world.is_dir():
            shutil.rmtree(target_world)
        target_world.mkdir(parents=True, exist_ok=True)
        for p in entries:
            shutil.move(str(p), str(target_world / p.name))
    else:
        # Переносим все верхние элементы: world, world_nether, world_the_end и т.п.
        for p in entries:
            dest = target_world if p == main else (sdir / p.name)
            if dest.exists():
                if dest.is_dir():
                    shutil.rmtree(dest)
                else:
                    dest.unlink()
            shutil.move(str(p), str(dest))

    props["level-name"] = target_world.name
    core_server.write_properties(server_name, props)
    shutil.rmtree(extract_to, ignore_errors=True)
    tmp.unlink(missing_ok=True)
    PROGRESS()


def Backup(server_name: str = "", file_name: str = "", server_backup: str = "", file_backup: str = ""):
    """Создаёт ZIP-бэкап и предлагает его скачать."""
    try:
        out = core_server.backup_server(server_name, file_backup or file_name or "")
    except Exception as exc:
        ERROR(f"Ошибка бэкапа: {exc}")
        return
    LOG(f"Архив создан: {config.format_path(out)}", icon="✅")
    with open(out, "rb") as fp:
        st.download_button("Download ZIP", data=fp.read(), file_name=out.name, mime="application/zip")


def LOGS(server_name: str) -> str:
    return core_server.logs(server_name, tail=400)


def GITHUB_GUIDE(choice: str) -> str:
    """Оригинальные разделы справки, обновлённые под Codespaces."""
    texts = {
        "What is Mine Colab [Improved]": """
        # :hear_no_evil:  First of all, what is Mine Colab [Improved]?

        Адаптация проекта Mine Colab [Improved] для **GitHub Codespaces** (Ubuntu x86_64):
        Minecraft-сервер, Streamlit-панель и Jupyter Notebook работают в одном Codespace
        с постоянным хранилищем `./Minecraft-server` и внешним доступом через **Playit.gg**.
        """,
        "Can Minecolab server online 24/7 ?": """
        # :moneybag:  Можно ли держать сервер 24/7?

        Codespace работает, пока не истекли лимиты аккаунта и он не остановлен/удалён.
        Остановка (Stop) сохраняет `/workspaces` — миры и конфиги не пропадают.
        При удалении Codespace данные надо заранее сохранить бэкапом (`scripts/backup.sh`).
        """,
        "Instructions": """
        # :page_with_curl: Instructions

        1. Откройте Codespace; Streamlit (порт 8501) и Jupyter (порт 8888) запускаются автоматически.
        2. В Streamlit зарегистрируйте владельца, создайте сервер и выберите объём ОЗУ.
        3. Настройте Playit.gg: `./scripts/playit.sh claim` → подтвердите ссылку →
           `./scripts/playit.sh exchange <code>` → создайте туннель Minecraft Java на `127.0.0.1:25565`
           в дашборде https://playit.gg/account/tunnels.
        4. Запустите сервер кнопкой **▶ Start** и подключайтесь по адресу из дашборда Playit.gg.

        После выхода Codespace из спящего режима: `./scripts/restart.sh` (или `postStartCommand` запустит UI сам).
        """,
        "How does it actually work ?": """
        # :zap:  Как это работает?

        1. Устанавливаются OpenJDK 8/17/21 (x86_64), screen и Python-зависимости.
        2. Все данные сервера, миры, конфиги и секрет playit хранятся в `./Minecraft-server`.
        3. `playitd` (x86_64) поднимает туннель до `127.0.0.1:25565` без systemd.
        4. Сервер запускается с Aikar's JVM flags и выбранным вами объёмом ОЗУ (`-Xms`/`-Xmx`).
        5. Streamlit (8501) и Jupyter Notebook (8888) пробрасываются через вкладку **Ports** Codespaces.
        """,
        "License": "## 🔮 **License:**\n\nGNU General Public License v3.0 (файл LICENSE в корне репозитория).",
        "Found a bug?": "## 🐛 Found a bug?\n\nСообщите об ошибке в Issues исходного проекта: https://github.com/N-aksif-N/MineColab_Improved/issues",
        "Notes": """
        ## 👍 Notes
        - Выбирайте Codespace с 4+ ядрами и 8+ ГБ ОЗУ (для сервера рекомендуется ~50% памяти).
        - Для доступа извне используйте Playit.gg; порт 25565 в Ports нужен только для локальной проверки.
        - Регулярно делайте бэкап: `./scripts/backup.sh`.
        - Google Colab и Google Drive в этой адаптации не используются.
        """,
    }
    return texts.get(choice, "")


def start_server_action(server_name: str, ram_mb: int) -> dict:
    st.session_state["Starting"][server_name] = ["🛑 Stop", True]
    try:
        res = core_server.start_server(server_name, ram_mb=ram_mb)
        st.session_state["ip"][server_name] = "Playit.gg → " + playit.dashboard_url()
        warning = config.ram_warning(res["ram_mb"])
        if warning:
            st.warning(warning)
        LOG(f"Сервер {server_name} запущен: {res['java']}, {res['ram_mb']} МБ", icon="✅")
        return res
    except Exception as exc:
        st.session_state["Starting"][server_name] = ["▶ Start", False]
        ERROR(f"Не удалось запустить сервер: {exc}")
        return {}


def stop_server_action(server_name: str) -> None:
    core_server.stop_server(server_name)
    st.session_state["Starting"][server_name] = ["▶ Start", False]
    st.session_state["ip"][server_name] = "___ Run Your Server ___"
    LOG(f"Сервер {server_name} остановлен", icon="🛑")


def playit_setup_panel() -> None:
    """Панель привязки агента Playit.gg прямо в Streamlit."""
    with st.container(border=True):
        st.subheader("🌐 Playit.gg (внешний адрес)")
        st.caption("Секрет агента и сокет хранятся в ./Minecraft-server/playit")
        col1, col2, col3 = st.columns(3)
        with col1:
            if st.button("Скачать / обновить playit-cli (x86_64)", use_container_width=True):
                try:
                    p = playit.install(force=True)
                    LOG(f"Установлены {p['playit'].name} и {p['playitd'].name}", icon="✅")
                except Exception as exc:
                    ERROR(f"Ошибка установки: {exc}")
        with col2:
            if st.button("Получить ссылку привязки", use_container_width=True):
                try:
                    code, url = playit.claim_start()
                    st.session_state["playit_code"] = code
                    st.session_state["playit_url"] = url
                    LOG("Откройте ссылку и подтвердите агент в браузере", icon="🔗")
                except Exception as exc:
                    ERROR(f"Ошибка: {exc}")
        with col3:
            if st.button("Подтвердить привязку", use_container_width=True,
                         disabled="playit_code" not in st.session_state):
                try:
                    playit.claim_exchange(st.session_state["playit_code"])
                    st.session_state.pop("playit_code", None)
                    LOG("Агент привязан, секрет сохранён", icon="✅")
                except Exception as exc:
                    ERROR(f"Ошибка: {exc}")

        if "playit_url" in st.session_state:
            st.markdown(f"**Откройте:** {st.session_state['playit_url']}")
            st.caption("После подтверждения создайте туннель Minecraft Java → 127.0.0.1:25565 в дашборде")
        st.markdown(f"Статус демона: **{'работает' if playit.daemon_running() else 'остановлен'}** | "
                    f"Секрет: **{'есть' if playit.has_secret() else 'не настроен'}**")
        st.link_button("Открыть дашборд Playit.gg (создать туннель / скопировать адрес)",
                       playit.dashboard_url())
        with st.expander("Лог playitd"):
            st.code(playit.logs(40), language="text")

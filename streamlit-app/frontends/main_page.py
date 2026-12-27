import streamlit as st
import streamlit_antd_components as sac
from streamlit_ace import st_ace
from jproperties import Properties
from os.path import exists
from time import sleep
from os import listdir
from json import load, dump
from datetime import datetime
from uuid import uuid5, NAMESPACE_DNS

from backends.settings import (
    Delete_server, Backup, Server_Properties, MAP, Install_server, SERVERSJAR,
    SET_SERVERCONFIG, booleen, LOGS, GITHUB_GUIDE, ONLINE, COLABCONFIG_LOAD,
    PROGRESS, ERROR, LOG, GET, drive_path, SERVERCONFIG, USER,
    require_auth, start_server_action, stop_server_action, ram_selector,
    playit_setup_panel,
)
from core import config, playit, server as core_server

user_name, user = require_auth()
server_name = user["user"][user_name].get("server_in_use", "")
if not server_name or not (drive_path / server_name / "colabconfig.txt").is_file():
    user["user"][user_name]["server_in_use"] = ""
    dump(user, open(USER, "w"))
    st.switch_page("frontends/choose_server.py")

permission = user["user"][user_name].get("permission", {})
if permission.get("owner"):
    permission = {"console": True, "software": True, "log viewing": True, "players": True,
                  "plugins/mods": True, "world": True, "server settings": True, "owner": True}
serverconfig = load(open(SERVERCONFIG))
colabconfig = COLABCONFIG_LOAD(server_name)


def _offline_uuid(name: str) -> str:
    return str(uuid5(NAMESPACE_DNS, f"OfflinePlayer:{name}"))


def _prop(props, key: str, default: str = "") -> str:
    """Безопасное чтение ключа server.properties.

    В новых версиях Minecraft часть старых ключей (spawn-monsters, spawn-animals,
    spawn-npcs и др.) отсутствует, поэтому jproperties.Properties.get() возвращает
    None. Работает и с Properties, и с обычным dict.
    """
    if props is None:
        return default
    item = props.get(key)
    if item is None:
        return default
    value = item.data if hasattr(item, "data") else item
    return default if value is None else str(value)


def _prop_index(options: list[str], value: str, default: str) -> int:
    try:
        return options.index(value)
    except ValueError:
        return options.index(default)


@st.fragment
def PLAYER_2(name):
    version = str(colabconfig["server_version"])
    if name == "Whitelist":
        filename = "whitelist.json"
    elif name == "OPs":
        filename = "ops.txt" if version <= "1.7.8" else "ops.json"
    elif name == "Banned players":
        filename = "banned-players.json"
    else:
        filename = "banned-ips.json"
    filepath = drive_path / server_name / filename

    if not filepath.exists():
        ERROR("Запустите сервер один раз, чтобы создались файлы игроков.")
        return
    st.header(filename)
    col1, col2 = st.columns(2, vertical_alignment="bottom")
    with col1:
        player_name = st.text_input("User name: ", value="")
    with col2:
        if st.button("Create", use_container_width=True):
            if player_name.strip():
                pname = player_name.strip()
                if filename == "ops.txt":
                    with open(filepath, "w", encoding="utf-8") as f:
                        f.write(pname)
                else:
                    player_id = _offline_uuid(pname)
                    resp = GET(f"https://playerdb.co/api/player/minecraft/{pname}")
                    if resp is not None and resp.json().get("code") == "player.found":
                        player_id = resp.json()["data"]["player"]["id"]
                    try:
                        content = load(open(filepath, encoding="utf-8"))
                        if not isinstance(content, list):
                            content = []
                    except Exception:
                        content = []
                    if filename == "ops.json":
                        content.append({"uuid": player_id, "name": pname, "level": "4"})
                    elif filename == "whitelist.json":
                        content.append({"uuid": player_id, "name": pname})
                    elif filename == "banned-players.json":
                        now = datetime.now().strftime("%d-%m-%Y %H:%M:%S")
                        content.append({"uuid": player_id, "name": pname, "created": f"{now} +0100",
                                        "source": "Console", "expires": "forever",
                                        "reason": "Set in the minecolab website"})
                    dump(content, open(filepath, "w", encoding="utf-8"))
                    PROGRESS()

    if filename == "ops.txt":
        LOG("Используйте ops.json для версий 1.7.10 и новее")
    elif filename in ("ops.json", "whitelist.json", "banned-players.json"):
        try:
            content = load(open(filepath, encoding="utf-8"))
            for player in content:
                with st.container(border=True):
                    col1, col2 = st.columns([12, 1], vertical_alignment="top")
                    with col1:
                        st.write(player.get("name", "?"))
                    with col2:
                        if st.button("🗑️", use_container_width=True, key=f"{player}_delete_btn"):
                            content.remove(player)
                            dump(content, open(filepath, "w", encoding="utf-8"))
                            st.rerun()
        except Exception:
            pass
    else:
        LOG("Эта функция находится в разработке.")


@st.fragment
def SERVER_TYPE_2(server_type, server_version):
    with st.container(border=True):
        st.header(server_type)
        col1, col2 = st.columns([7, 4])
        with col1:
            version = st.selectbox("Version: ", tuple(server_version), index=None)
        with col2:
            tunnel_service = st.selectbox(
                "Tunnel service ", ("playit", "argo", "ngrok", "none"), index=0
            )
        ram = ram_selector("software_ram_mb", colabconfig.get("ram_mb"))
        change = st.button("Change", use_container_width=True)
        if change is False or version is None:
            st.stop()
        try:
            SET_SERVERCONFIG(tunnel_service, server_name, ram)
            Delete_server(server_name, software=True)
            Install_server(server_name, server_type, version, tunnel_service, ram)
            user["user"][user_name]["server_in_use"] = server_name
            dump(user, open(USER, "w"))
            st.session_state["Starting"][server_name] = ["▶ Start", False]
            st.session_state["ip"][server_name] = "___ Run Your Server ___"
            LOG("Программное обеспечение обновлено", icon="✅")
            st.rerun()
        except Exception as exc:
            ERROR(f"Ошибка смены ПО: {exc}")


@st.fragment
def CONSOLE_FRAGMENT():
    st.header("Console")
    if not core_server.is_running(server_name):
        st.info("Сервер остановлен. Запустите его на вкладке Server.")
        return
    st.caption("Команды отправляются в консоль сервера через screen.")
    command = st.text_input("Команда (например: list, say привет, whitelist add Steve)", key="mc_cmd")
    col1, col2 = st.columns([1, 6])
    with col1:
        if st.button("Send", use_container_width=True) and command.strip():
            if core_server.send_command(server_name, command.strip()):
                LOG("Команда отправлена", icon="✅")
            else:
                ERROR("Не удалось отправить команду")
    with col2:
        if st.button("Обновить лог", use_container_width=True):
            st.rerun()
    st_ace(value=LOGS(server_name), readonly=True, language="plain_text", show_gutter=True, height=500)


def main():
    st.markdown(""" <style> section[data-testid="stSidebar"] {width: 275px !important;} </style> """,
                unsafe_allow_html=True)
    with st.sidebar:
        st.markdown(f'<p style="text-align:center">{user_name}</p>', unsafe_allow_html=True)

        if ONLINE(server_name, status=True) == "Offline":
            st.error("Offline")
        else:
            st.success("Online")
        st.caption(f"ОЗУ: {config.get_ram_mb(server_name)} МБ / ~{config.total_ram_mb()} МБ")

        stype = colabconfig["server_type"]
        if stype in ("paper", "purpur"):
            choice_1 = "Plugins"
        elif stype in ("forge", "fabric", "neoforge", "quilt"):
            choice_1 = "Mods"
        elif stype in ("arclight", "mohist", "banner"):
            choice_1 = "Plugins/Mods"
        else:
            choice_1 = ""

        items = [
            sac.MenuItem(label="Server", icon="amd"),
            sac.MenuItem(label="Console", icon="caret-right-fill"),
            sac.MenuItem(label="Log", icon="journal"),
            sac.MenuItem(label="Settings", icon="gear"),
            sac.MenuItem(label="Software", icon="cloud-arrow-up-fill"),
        ]
        if choice_1:
            items.append(sac.MenuItem(label=choice_1, icon="git"))
        items += [
            sac.MenuItem(label="Player", icon="person-fill"),
            sac.MenuItem(label="Worlds", icon="globe"),
            sac.MenuItem(label="Acess", icon="person-add"),
            sac.MenuItem(label="Playit.gg", icon="cloud"),
            sac.MenuItem(type="divider"),
            sac.MenuItem(label="Instructions"),
        ]
        choice = sac.menu(items, variant="left-bar", open_all=True)

    if choice == "Instructions":
        st.markdown("""
          <h1 align="center">Mine Colab [Improved]</h1>
          <p align="center">Minecraft Server on GitHub Codespaces + Playit.gg</p>
        """, unsafe_allow_html=True)
        choice_ = st.selectbox("Frequent Question", (
            "What is Mine Colab [Improved]", "Can Minecolab server online 24/7 ?",
            "Instructions", "How does it actually work ?", "License", "Found a bug?", "Notes"))
        st.markdown(GITHUB_GUIDE(choice_))

    elif choice == "Server":
        # Синхронизируем кнопку с реальным статусом (сервер мог быть запущен из CLI/Notebook)
        is_online = ONLINE(server_name, status=True) == "Online"
        st.session_state["Starting"][server_name] = ["🛑 Stop", True] if is_online else ["▶ Start", False]
        with st.container(border=True):
            col1, tmp, col2, tmp, col3 = st.columns([1, 3, 1, 3, 1], vertical_alignment="bottom")
            with col1:
                try:
                    max_player = core_server.read_properties(server_name).get("max-players", 20)
                except Exception:
                    max_player = 20
                st.button(str(ONLINE(server_name, player=True)) + " / " + str(max_player), disabled=True)
            with col3:
                if ONLINE(server_name, status=True) == "Offline":
                    st.error("Offline")
                else:
                    st.success("Online")
            with col2:
                st.markdown(f'<h3 style="text-align:center">{server_name}</h3><br>', unsafe_allow_html=True)
                if st.button(st.session_state["Starting"][server_name][0], use_container_width=True):
                    if ONLINE(server_name, status=True) == "Online":
                        stop_server_action(server_name)
                    else:
                        start_server_action(server_name, int(st.session_state.get("server_ram_mb", config.get_ram_mb(server_name))))
                    st.rerun()

        col1, tmp, col4 = st.columns([2, 2, 4], vertical_alignment="top")
        with col4:
            tunnel = colabconfig["tunnel_service"]
            with st.container(border=True):
                ip = st.session_state["ip"][server_name]
                if is_online and str(ip).startswith("___"):
                    ip = "Playit.gg → " + playit.dashboard_url()
                st.markdown(f"<center>IP:&nbsp;&nbsp;{ip}</center><br>", unsafe_allow_html=True)
                st.caption(f"Туннель: {tunnel} | Секрет playit: {'настроен' if playit.has_secret() else 'не настроен'}")
                if st.button("Log out", use_container_width=True):
                    user["user"][user_name]["server_in_use"] = ""
                    dump(user, open(USER, "w"))
                    sleep(1)
                    st.switch_page("frontends/choose_server.py")
                if st.button("Delete", use_container_width=True):
                    Delete_server(server_name)
                    user["user"][user_name]["server_in_use"] = ""
                    dump(user, open(USER, "w"))
                    sleep(1)
                    st.switch_page("frontends/choose_server.py")
        with col1:
            with st.container(border=True):
                st.markdown(f"""
                  **Server type**&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;:&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;{colabconfig['server_type']}

                  **Server version**&nbsp;:&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;{colabconfig['server_version']}

                  **Tunnel server**&nbsp;&nbsp;&nbsp;:&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;{tunnel}
                """, unsafe_allow_html=True)
        st.divider()
        with st.container(border=True):
            st.subheader("Выделение ОЗУ перед запуском")
            ram_mb = ram_selector("server_ram_mb", config.get_ram_mb(server_name))
            st.caption("Изменение вступает в силу при следующем запуске сервера. "
                       "Можно также задать переменную окружения MINECRAFT_RAM_MB.")
            if st.button("Применить объём ОЗУ к конфигу", use_container_width=True):
                config.save_colabconfig(server_name, {**colabconfig, "ram_mb": ram_mb})
                LOG(f"ОЗУ {ram_mb} МБ сохранено", icon="✅")
        playit_setup_panel()

    elif choice == "Console":
        if permission.get("console"):
            CONSOLE_FRAGMENT()
        else:
            st.warning("You do not have permission to get access to this page.")

    elif choice == "Settings":
        if permission.get("server settings"):
            props_path = drive_path / server_name / "server.properties"
            if not props_path.exists():
                ERROR("Запустите сервер перед редактированием server.properties")
            else:
                st.divider()
                with st.container(border=True):
                    col1, col2 = st.columns([1.4, 4], vertical_alignment="center")
                    with col2:
                        with st.container(border=True):
                            st.markdown(f"<center>Server:&nbsp;&nbsp;{server_name}</center>", unsafe_allow_html=True)
                            motd = core_server.read_properties(server_name).get("motd", "")
                            motd_ = st.text_input("MOTD: ", value=str(motd))
                        if st.button("Change MOTD", use_container_width=True):
                            props = core_server.read_properties(server_name)
                            props["motd"] = motd_
                            core_server.write_properties(server_name, props)
                            PROGRESS()
                    with col1:
                        icon_file = drive_path / server_name / "server-icon.png"
                        if icon_file.exists():
                            st.image(str(icon_file), width=128)
                        else:
                            st.caption("Иконка не задана")
                        uploaded_file = st.file_uploader(
                            "Иконка сервера (PNG 64×64)", type=["png"], key="server_icon_upload"
                        )
                        if uploaded_file is not None:
                            data = uploaded_file.getvalue()
                            if len(data) >= 24 and data[:8] == b"\x89PNG\r\n\x1a\n":
                                w = int.from_bytes(data[16:20], "big")
                                h = int.from_bytes(data[20:24], "big")
                                if (w, h) != (64, 64):
                                    st.warning(f"Minecraft требует PNG 64×64, загружен {w}×{h}")
                            with open(icon_file, "wb") as f:
                                f.write(data)
                            PROGRESS()

                st.divider()
                st.subheader("Server properties")
                sp = Properties()
                with open(props_path, "rb") as f:
                    sp.load(f, "utf-8")
                with st.container(border=True):
                    col1, col2, col3 = st.columns(3, vertical_alignment="top")
                    with col1:
                        Slots = st.slider("Slots", 0, 100, int(_prop(sp, "max-players", "20")), 1)
                        Whitelist = st.checkbox("Whitelist", value=booleen(_prop(sp, "white-list", "false")))
                        Cracked = st.checkbox("Cracked", value=not booleen(_prop(sp, "online-mode", "true")),
                                              help="Cracked = офлайн-режим: online-mode=false в server.properties")
                        Fly = st.toggle("Fly", value=booleen(_prop(sp, "allow-flight", "false")))
                        Monsters = st.toggle("Monsters", value=booleen(_prop(sp, "spawn-monsters", "true")))
                    with col2:
                        Spawn_protection = st.slider("Spawn Protection", 0, 100, int(_prop(sp, "spawn-protection", "16")), 1)
                        PVP = st.toggle("PVP", value=booleen(_prop(sp, "pvp", "true")))
                        Command_block = st.toggle("Commandblocks", value=booleen(_prop(sp, "enable-command-block", "false")))
                        Animals = st.checkbox("Animals", value=booleen(_prop(sp, "spawn-animals", "true")))
                        Resource_pack_required = st.checkbox("Resource pack required", value=booleen(_prop(sp, "require-resource-pack", "false")))
                    with col3:
                        list_1 = ["peaceful", "easy", "normal", "hard"]
                        list_2 = ["survival", "creative", "adventure", "spectator"]
                        Difficulty = st.selectbox("Difficulty", list_1,
                                                  index=_prop_index(list_1, _prop(sp, "difficulty", "normal"), "normal"))
                        Gamemode = st.selectbox("Gamemode", list_2,
                                                index=_prop_index(list_2, _prop(sp, "gamemode", "survival"), "survival"))
                        Villagers = st.checkbox("Villagers", value=booleen(_prop(sp, "spawn-npcs", "true")))
                        Nether = st.checkbox("Nether", value=booleen(_prop(sp, "allow-nether", "true")))
                        Force_gamemode = st.toggle("Force Gamemode", value=booleen(_prop(sp, "force-gamemode", "false")))
                    col1, col2 = st.columns([10, 1], vertical_alignment="bottom")
                    with col1:
                        Resource_pack = st.text_input("Resource pack: ", value=_prop(sp, "resource-pack", ""))
                        Resource_pack_prompt = st.text_input("Resource pack prompt: ", value=_prop(sp, "resource-pack-prompt", ""))
                    with col2:
                        if st.button("Save", use_container_width=True):
                            Server_Properties(sp, server_name, Slots, Gamemode, Difficulty, Cracked,
                                              PVP, Command_block, Fly, Villagers, Animals, Monsters,
                                              Whitelist, Nether, Force_gamemode, Spawn_protection,
                                              Resource_pack_required, Resource_pack, Resource_pack_prompt)
        else:
            st.warning("You do not have permission to get access to this page.")

    elif choice == "Worlds":
        if permission.get("world"):
            if not (drive_path / server_name / "logs" / "latest.log").exists():
                ERROR("Сначала запустите сервер")
            else:
                world_ = [i for i in listdir(drive_path / server_name) if "world" in i]
                st.header("Worlds ")
                with st.container(border=True):
                    st.caption(
                        "Загрузка через браузер: не более 20 МБ (лимит прокси Codespaces Ports; "
                        "большие архивы импортируйте из файла ниже). "
                        "В архиве должна быть папка с level.dat или папки world / world_nether / world_the_end. "
                        "Текущий мир будет заменён — сначала остановите сервер."
                    )
                    uploaded_world = st.file_uploader("Загрузить мир (.zip)", type=["zip"], key="upload_world_zip")
                    if st.button("Заменить мир", type="primary", disabled=uploaded_world is None):
                        if core_server.is_running(server_name):
                            ERROR("Сначала остановите сервер (вкладка Server → 🛑 Stop)")
                        else:
                            MAP(server_name, "", world_, "world",
                                uploaded_world.getvalue(), uploaded_world.name)
                            st.rerun()
                with st.container(border=True):
                    st.subheader("Импорт из файла внутри Codespace (без ограничения размера)")
                    st.caption(
                        "Если браузерная загрузка даёт ошибку 413 (лимит прокси Codespaces Ports ~20 МБ), "
                        "перетащите ZIP в папку `Minecraft-server` через проводник VS Code и выберите файл ниже."
                    )
                    local_zips = sorted({
                        str(p.relative_to(config.DATA_DIR))
                        for folder in (config.DATA_DIR, config.INCOMING_DIR)
                        for p in folder.glob("*.zip")
                    })
                    selected_zip = st.selectbox("ZIP-файл в Codespace", local_zips, index=None,
                                                placeholder="Выберите .zip", key="local_world_zip")
                    manual_path = st.text_input("Или укажите путь к .zip вручную", key="local_world_path")
                    if st.button("Импортировать из файла", type="primary",
                                 disabled=not (selected_zip or manual_path.strip())):
                        if core_server.is_running(server_name):
                            ERROR("Сначала остановите сервер (вкладка Server → 🛑 Stop)")
                        else:
                            try:
                                target = core_server.import_world_from_zip(
                                    server_name, selected_zip or manual_path.strip(), "world"
                                )
                                LOG(f"Мир импортирован в {config.format_path(target)}", icon="✅")
                                st.rerun()
                            except Exception as exc:
                                ERROR(f"Ошибка импорта мира: {exc}")
                for world in world_:
                    with st.expander(f"World: {world}") as expander:
                        col1, col2, col3 = st.columns([6, 3.5, 2.5])
                        with col2:
                            if expander.button("Upload", use_container_width=True, key=f"expander_{world}"):
                                seed = expander.text_input("Seed map: ", placeholder="Оставьте пустым для загрузки ZIP",
                                                           key=f"expander_{world}_3", value="")
                                uploaded_file = expander.file_uploader("Upload", label_visibility="collapsed",
                                                                        key=f"expender_{world}_4")
                                if uploaded_file is not None or seed:
                                    MAP(server_name, seed, world_, world,
                                        uploaded_file.getvalue() if uploaded_file else None,
                                        uploaded_file.name if uploaded_file else "")
                        with col3:
                            if expander.button("Download", use_container_width=True, key=f"expander_{world}_2"):
                                Backup(server_name=server_name, file_name=world)
                st.divider()
                st.subheader("Полный бэкап сервера")
                with st.container(border=True):
                    label = st.text_input("Метка бэкапа (необязательно)", key="backup_label")
                    if st.button("Create server ZIP backup", use_container_width=True):
                        Backup(server_name=server_name, file_backup=label)
        else:
            st.warning("You do not have permission to get access to this page.")

    elif choice == "Log":
        if permission.get("log viewing"):
            if (drive_path / server_name / "logs" / "latest.log").exists():
                st.header("Server Logs ")
                if st.button("Обновить"):
                    st.rerun()
                st_ace(value=LOGS(server_name), readonly=True, language="plain_text", show_gutter=True, height=600)
            else:
                ERROR("Файл latest.log не найден")
        else:
            st.warning("You do not have permission to get access to this page.")

    elif choice == "Software":
        if permission.get("software"):
            SERVERJAR_ = ["vanilla", "purpur", "fabric", "arclight", "snapshot", "paper",
                          "forge", "mohist", "velocity", "banner"]
            st.header("Software")
            placeholder = st.empty()
            picked = None
            with placeholder.container(border=True):
                col1, col2, col3 = st.columns(3, vertical_alignment="top")
                with col1:
                    for t in SERVERJAR_[0:4]:
                        if st.button(f":green[{t}]", use_container_width=True, key=f"sw_{t}"):
                            picked = t
                with col2:
                    for t in SERVERJAR_[4:8]:
                        if st.button(f":green[{t}]", use_container_width=True, key=f"sw_{t}"):
                            picked = t
                with col3:
                    st.button("", use_container_width=True, disabled=True, key="ex_1")
                    for t in SERVERJAR_[8:10]:
                        if st.button(f":green[{t}]", use_container_width=True, key=f"sw_{t}"):
                            picked = t
            if picked:
                try:
                    versions = SERVERSJAR(picked, "", all=True)
                    placeholder.empty()
                    SERVER_TYPE_2(picked, versions)
                except Exception as exc:
                    ERROR(f"Не удалось получить список версий: {exc}")
        else:
            st.warning("You do not have permission to get access to this page.")

    elif choice in ("Plugins", "Mods", "Plugins/Mods"):
        if permission.get("plugins/mods"):
            folder_name = "mods" if choice == "Mods" else "plugins"
            folder = drive_path / server_name / folder_name
            folder.mkdir(parents=True, exist_ok=True)
            st.header(choice)
            st.caption(f"Каталог: {config.format_path(folder)}")
            uploaded = st.file_uploader(f"Загрузить .jar в {folder_name}/", type=["jar"], accept_multiple_files=True)
            if uploaded:
                for item in uploaded:
                    (folder / item.name).write_bytes(item.getvalue())
                LOG(f"Загружено файлов: {len(uploaded)}", icon="✅")
                st.rerun()
            jars = sorted(p.name for p in folder.glob("*.jar"))
            for name_jar in jars:
                col1, col2 = st.columns([10, 1])
                with col1:
                    st.write(name_jar)
                with col2:
                    if st.button("🗑️", key=f"del_{folder_name}_{name_jar}"):
                        (folder / name_jar).unlink(missing_ok=True)
                        st.rerun()
            if not jars:
                st.info("Пока нет установленных файлов.")
        else:
            st.warning("You do not have permission to get access to this page.")

    elif choice == "Acess":
        if permission.get("owner"):
            st.header("Share access")
            col1, col2 = st.columns(2, vertical_alignment="bottom")
            with col1:
                st.text_input("User name: ", label_visibility="collapsed", placeholder="User name", key="user_")
            with col2:
                if st.button("Create", use_container_width=True):
                    u = st.session_state["user_"].strip()
                    if not u:
                        ERROR("Введите имя пользователя")
                    elif u in user["user"]:
                        ERROR("This username already exists")
                    else:
                        user["user"][u] = {
                            "permission": {"console": False, "software": False, "log viewing": False,
                                           "players": False, "plugins/mods": False, "world": False,
                                           "server settings": False, "owner": False},
                            "user_id": [], "server_in_use": "",
                        }
                        dump(user, open(USER, "w"))
                        LOG(f"Пользователь {u} создан", icon="✅")
                        st.rerun()
            for u in [k for k in user["user"] if k != "authtoken"]:
                with st.expander(f"User: {u}"):
                    with st.container(border=True):
                        col1, col2, col3 = st.columns(3, vertical_alignment="bottom")
                        perms = user["user"][u]["permission"]
                        with col1:
                            st.checkbox("Run/stop server", value=perms.get("console", False), key=f"{u}console")
                            st.checkbox("Software", value=perms.get("software", False), key=f"{u}server_type")
                            st.checkbox("Player Management", value=perms.get("players", False), key=f"{u}players")
                        with col2:
                            st.checkbox("Log viewing", value=perms.get("log viewing", False), key=f"{u}logs")
                            st.checkbox("World", value=perms.get("world", False), key=f"{u}worlds")
                            st.checkbox("Install plugins/mods", value=perms.get("plugins/mods", False), key=f"{u}plugins/mods")
                        with col3:
                            st.checkbox("Server settings", value=perms.get("server settings", False), key=f"{u}server_settings")
                            st.checkbox("Administration", value=perms.get("owner", False), key=f"{u}administration")
                        tmp, col1, col2 = st.columns([8, 1, 1], vertical_alignment="top")
                        with col2:
                            if st.button("Save", use_container_width=True, key=f"{u}_save"):
                                user["user"][u]["permission"] = {
                                    "console": st.session_state[f"{u}console"],
                                    "software": st.session_state[f"{u}server_type"],
                                    "log viewing": st.session_state[f"{u}logs"],
                                    "players": st.session_state[f"{u}players"],
                                    "plugins/mods": st.session_state[f"{u}plugins/mods"],
                                    "world": st.session_state[f"{u}worlds"],
                                    "server settings": st.session_state[f"{u}server_settings"],
                                    "owner": st.session_state[f"{u}administration"],
                                }
                                dump(user, open(USER, "w"))
                                LOG("Права сохранены", icon="✅")
                        with col1:
                            if st.button("Remove", use_container_width=True, key=f"{u}_remove"):
                                del user["user"][u]
                                dump(user, open(USER, "w"))
                                st.rerun()
        else:
            st.warning("You do not have permission to get access to this page.")

    elif choice == "Player":
        if permission.get("players"):
            placeholder = st.empty()
            with placeholder.container():
                button_list = ["Whitelist", "OPs", "Banned players", "Banned IPs"]
                button = sac.buttons([
                    sac.ButtonsItem(label=button_list[0], icon="", color="green"),
                    sac.ButtonsItem(label=button_list[1], icon="", color="red"),
                    sac.ButtonsItem(label=button_list[2], icon="", color="violet"),
                    sac.ButtonsItem(label=button_list[3], icon="", color="blue"),
                ], index=None, align="center", variant="filled", use_container_width=True)
            if button and button != "None":
                placeholder.empty()
                sleep(0.3)
                PLAYER_2(button)
        else:
            st.warning("You do not have permission to get access to this page.")

    elif choice == "Playit.gg":
        playit_setup_panel()
        st.divider()
        st.subheader("Лог демона playitd")
        st.code(playit.logs(80), language="text")

    else:
        st.write("Are comming")


main()

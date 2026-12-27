import streamlit as st
from time import sleep
from json import load, dump

from backends.settings import (
    Install_server, PROGRESS, SET_SERVERCONFIG, USER, drive_path,
    ERROR, require_auth, ram_selector, LOG,
)

user_name, user = require_auth()
drive_dir = [p.name for p in drive_path.iterdir() if p.is_dir() and (p / "colabconfig.txt").is_file()]

st.header("Creating server:")
server_name = st.text_input("Server name: ")
tunnel_service = st.selectbox(
    "Tunnel service: ",
    ("playit", "argo", "ngrok", "none"),
    index=0,
    help="Playit.gg — рекомендуемый туннель для Codespaces (внешний IP без порт-форвардинга).",
)
ram_mb = ram_selector("create_ram_mb")

st.subheader("Extra options: ")
col1, col2, col3 = st.columns(3, vertical_alignment="bottom")
with col1:
    if st.button("Create", use_container_width=True):
        if not server_name.strip():
            ERROR("Введите имя сервера")
        elif server_name.strip() in drive_dir:
            ERROR("Сервер с таким именем уже существует. Укажите другое имя.")
        else:
            name = server_name.strip()
            try:
                SET_SERVERCONFIG(tunnel_service, name, ram_mb)
                Install_server(name, "vanilla", "vanilla - latest_version", tunnel_service, ram_mb)
                user["user"][user_name]["server_in_use"] = name
                dump(user, open(USER, "w"))
                st.session_state["ip"][name] = "___ Run Your Server ___"
                st.session_state["Starting"][name] = ["▶ Start", False]
                LOG(f"Сервер {name} создан ({ram_mb} МБ ОЗУ, туннель {tunnel_service})", icon="✅")
                PROGRESS()
                st.switch_page("frontends/main_page.py")
            except Exception as exc:
                ERROR(f"Не удалось создать сервер: {exc}")
with col2:
    if st.button("Exit to login page", use_container_width=True):
        st.session_state["username"] = None
        st.switch_page("frontends/login.py")
with col3:
    if st.button("Exit to main page", use_container_width=True):
        if drive_dir:
            user["user"][user_name]["server_in_use"] = drive_dir[0]
            dump(user, open(USER, "w"))
            sleep(1)
            st.switch_page("frontends/main_page.py")
        else:
            ERROR("Сначала создайте сервер")
st.warning("Не меняйте имя сервера во время создания.")

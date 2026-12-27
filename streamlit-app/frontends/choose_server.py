import streamlit as st
from time import sleep
from json import load, dump

from backends.settings import (
    ERROR, COLABCONFIG_LOAD, PROGRESS, SERVERCONFIG, drive_path, USER,
    ONLINE, require_auth, playit_setup_panel, ram_limit_info,
)

user_name, user = require_auth()
serverconfig = load(open(SERVERCONFIG))
drive_dir = [p.name for p in drive_path.iterdir() if p.is_dir() and (p / "colabconfig.txt").is_file()]

if not drive_dir:
    ERROR("Create your server first")
    sleep(1)
    st.switch_page("frontends/create_page_1.py")

if user["user"][user_name]["server_in_use"]:
    st.switch_page("frontends/main_page.py")

selected = None
if user.get("choose", True):
    st.header("Available servers: ")
    for server in drive_dir:
        colabconfig = COLABCONFIG_LOAD(server)
        if colabconfig["server_type"] is False:
            continue
        status = ":green[Online]" if ONLINE(server, status=True) == "Online" else ":red[Offline]"
        with st.expander(f"**:blue[{server}]** - {status}", expanded=True):
            col1, col2 = st.columns(2, vertical_alignment="bottom")
            with col1:
                st.markdown("<br>")
                st.markdown(
                    f"<br>{str(colabconfig['server_type']).capitalize()} - {colabconfig['server_version']}"
                    f" | ОЗУ: {colabconfig.get('ram_mb', 'авто')} МБ"
                    f" | Туннель: {colabconfig.get('tunnel_service', 'playit')}",
                    unsafe_allow_html=True,
                )
            with col2:
                if st.button("Select", key=f"{server}button", use_container_width=True):
                    selected = server

    st.subheader("Extra options: ")
    col1, col2 = st.columns(2, vertical_alignment="bottom")
    with col1:
        if st.button("New Server", use_container_width=True):
            st.switch_page("frontends/create_page_1.py")
    with col2:
        if st.button("Use Default", use_container_width=True):
            user["user"][user_name]["server_in_use"] = drive_dir[0]
            dump(user, open(USER, "w"))
            sleep(1)
            st.switch_page("frontends/main_page.py")
    if st.button("Change visibility", use_container_width=True):
        user["choose"] = False
        dump(user, open(USER, "w"))
        sleep(1)
        st.rerun()

    if selected:
        if selected not in serverconfig["server_list"]:
            serverconfig["server_list"].append(selected)
        dump(serverconfig, open(SERVERCONFIG, "w"))
        user["user"][user_name]["server_in_use"] = selected
        dump(user, open(USER, "w"))
        sleep(1)
        PROGRESS()
        st.switch_page("frontends/main_page.py")
else:
    user["user"][user_name]["server_in_use"] = drive_dir[0]
    dump(user, open(USER, "w"))
    sleep(1)
    st.switch_page("frontends/main_page.py")

st.divider()
playit_setup_panel()
st.caption(f"Директория данных: {drive_path} | Доступная ОЗУ: ~{ram_limit_info()[1]} МБ")

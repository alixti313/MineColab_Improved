import streamlit as st
from random import choices
from string import ascii_letters
from json import load, dump
from time import sleep

from backends.settings import ERROR, USER, current_user

user = load(open(USER))
if current_user() and current_user() in user.get("user", {}):
    st.switch_page("frontends/choose_server.py")

registered = [k for k in user.get("user", {}) if k != "authtoken"]
container = st.container()
if not registered:
    text = "Sign up"
else:
    text = "Log in"
container.title(text)
container.caption("Локальный вход для GitHub Codespaces (без Google Colab)")
container.text_input("Username: ", value="", key="user_name")
tmp, col2 = st.columns([9, 1], vertical_alignment="top")
with col2:
    st.button(text, use_container_width=True, key=f"{text}_btn")

if st.session_state[f"{text}_btn"] is True and st.session_state["user_name"].strip():
    name = st.session_state["user_name"].strip()
    if text == "Sign up":
        authtoken = "".join(choices(ascii_letters, k=20))
        container.code(authtoken)
        container.warning("Сохраните этот owner authtoken — он понадобится для повторного входа и для добавления других пользователей.")
        user["user"]["authtoken"] = authtoken
        user["user"][name] = {
            "permission": {
                "console": True, "software": True, "log viewing": True, "players": True,
                "plugins/mods": True, "world": True, "server settings": True, "owner": True,
            },
            "user_id": [],
            "server_in_use": "",
        }
        dump(user, open(USER, "w"))
        st.session_state["username"] = name
        sleep(1)
        st.switch_page("frontends/choose_server.py")
    elif name in user["user"]:
        container.text_input("Your authtoken: ", key="authtoken")
        if st.session_state.get("authtoken") == user["user"]["authtoken"]:
            st.session_state["username"] = name
            sleep(1)
            st.switch_page("frontends/choose_server.py")
        elif "authtoken" in st.session_state:
            ERROR("Invalid username or password")
    else:
        ERROR("Invalid username or password")

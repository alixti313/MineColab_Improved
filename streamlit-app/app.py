import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import streamlit as st
from core import config
from core.config import ensure_dirs, ensure_owner, load_serverconfig

ensure_dirs()
owner = ensure_owner()
serverconfig = load_serverconfig()

st.set_page_config(
    page_title="Minecolab [Codespaces]",
    page_icon="⛏️",
    layout="wide",
)

# Опциональный общий PIN, если порт 8501 сделан Public для друзей.
# Задаётся переменной окружения STREAMLIT_ACCESS_PIN в Codespaces.
pin = config.access_pin()
if pin and st.session_state.get("pin_ok") != pin:
    st.title("Minecraft Server")
    entered = st.text_input("PIN для доступа к панели", type="password", key="pin_input")
    if st.button("Войти", type="primary") and entered == pin:
        st.session_state["pin_ok"] = pin
        st.rerun()
    elif entered and entered != pin:
        st.error("Неверный PIN")
    st.stop()

pg = st.navigation([
    st.Page("frontends/choose_server.py", title="Servers"),
    st.Page("frontends/main_page.py", title="Control"),
    st.Page("frontends/create_page_1.py", title="Create"),
], position="hidden")

st.session_state.setdefault("Starting", {})
st.session_state.setdefault("ip", {})
st.session_state["username"] = owner
for server in serverconfig["server_list"]:
    st.session_state["Starting"].setdefault(server, ["▶ Start", False])
    st.session_state["ip"].setdefault(server, "___ Run Your Server ___")

pg.run()

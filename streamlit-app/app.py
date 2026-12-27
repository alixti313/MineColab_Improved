import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import streamlit as st
from core.config import ensure_dirs, load_serverconfig

ensure_dirs()
serverconfig = load_serverconfig()

st.set_page_config(
    page_title="Minecolab [Codespaces]",
    page_icon="https://raw.githubusercontent.com/N-aksif-N/MineColab/master/minecolab.png",
    layout="wide",
)

pg = st.navigation([
    st.Page("frontends/login.py", title="Login"),
    st.Page("frontends/choose_server.py", title="Servers"),
    st.Page("frontends/main_page.py", title="Control"),
    st.Page("frontends/create_page_1.py", title="Create"),
], position="hidden")

st.session_state.setdefault("Starting", {})
st.session_state.setdefault("ip", {})
for server in serverconfig["server_list"]:
    st.session_state["Starting"].setdefault(server, ["▶ Start", False])
    st.session_state["ip"].setdefault(server, "___ Run Your Server ___")
st.session_state.setdefault("username", None)

pg.run()

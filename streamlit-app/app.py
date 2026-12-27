import hmac
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import streamlit as st

from core import config, server as core_server
from core.config import ensure_dirs, ensure_owner, load_serverconfig

ensure_dirs()
owner = ensure_owner()
serverconfig = load_serverconfig()

st.set_page_config(
    page_title="Minecolab [Codespaces]",
    page_icon="⛏️",
    layout="wide",
)

OWNER_COOKIE = "mci_owner"
guest_pin = config.access_pin()
owner_pin = config.owner_pin()
cookies = st.context.cookies or {}
is_owner = hmac.compare_digest(str(cookies.get(OWNER_COOKIE, "")), config.ensure_owner_token())


def _grant_owner(token: str) -> None:
    """Запоминает владельца в cookie браузера: дальше полный доступ без PIN."""
    page = config.DATA_DIR / ".owner_cookie.html"
    page.write_text(
        "<!doctype html><meta charset='utf-8'><script>"
        f"document.cookie='{OWNER_COOKIE}={token}; path=/; "
        "max-age=31536000; SameSite=Lax'; window.parent.location.reload();"
        "</script>",
        encoding="utf-8",
    )
    st.iframe(page, height=1)
    st.stop()


def _render_guest() -> None:
    """Режим друга: только кнопка ▶ Запустить сервер, без остальных элементов."""
    name = (serverconfig.get("server_list") or [None])[0]
    st.title("Minecraft Server")
    online = bool(name and core_server.is_running(name))
    st.markdown(f"**Статус:** {'🟢 Online' if online else '⚪ Offline'}")
    if online:
        st.info("Сервер уже запущен.")
    elif name and st.button("▶ Запустить сервер", type="primary", use_container_width=True):
        try:
            core_server.start_server(name, ram_mb=config.get_ram_mb(name))
            st.rerun()
        except Exception as exc:
            st.error(f"Не удалось запустить сервер: {exc}")
    address = serverconfig.get("playit_address", "")
    if address:
        st.caption(f"Адрес подключения: {address}")


if (guest_pin or owner_pin) and not is_owner:
    if st.session_state.get("guest_ok"):
        _render_guest()
        st.stop()

    st.title("Minecraft Server")
    entered_guest = st.text_input("PIN для запуска сервера", type="password", key="guest_pin_input")
    entered_owner = (
        st.text_input("PIN владельца (полный доступ)", type="password", key="owner_pin_input")
        if owner_pin else ""
    )
    if st.button("Войти", type="primary"):
        if owner_pin and hmac.compare_digest(entered_owner, owner_pin):
            _grant_owner(config.ensure_owner_token())
        elif guest_pin and hmac.compare_digest(entered_guest, guest_pin):
            st.session_state["guest_ok"] = True
            st.rerun()
        else:
            st.error("Неверный PIN")
    st.stop()

# Полный доступ владельца (без PIN)
pg = st.navigation([
    st.Page("frontends/choose_server.py", title="Servers"),
    st.Page("frontends/main_page.py", title="Control"),
    st.Page("frontends/create_page_1.py", title="Create"),
], position="hidden")

st.session_state.setdefault("Starting", {})
st.session_state.setdefault("ip", {})
st.session_state["username"] = owner
for server_name in serverconfig["server_list"]:
    st.session_state["Starting"].setdefault(server_name, ["▶ Start", False])
    st.session_state["ip"].setdefault(server_name, "___ Run Your Server ___")

pg.run()

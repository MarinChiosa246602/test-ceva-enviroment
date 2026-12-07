"""The password check in front of the pages when they run on a server.

On a laptop nothing changes: no password is set, the page listens on 127.0.0.1 and opens at once.

On a server the page listens on a network address (CEVA_SERVER_ADDRESS, see apps/launch.py) and
shows CEVA ticket text, so it must not be open to the network. Then CEVA_APP_PASSWORD holds the
password (set in the platform, never in the repository) and gate() shows only a password box until
the right password is typed. Nothing else of the page is drawn before that.

What this is, and what it is not:
  - one shared password, compared in constant time; it is not a user system;
  - wrong passwords are slowed down (one second each) and, after MAX_TRIES wrong ones within
    WINDOW seconds, every try is refused for the rest of the window;
  - the password travels as plain HTTP unless the platform puts HTTPS in front of the page.
"""

import hmac
import os
import time

import streamlit as st

from ceva_helper.apps.launch import PASSWORD_ENV, is_loopback

LOGGED_IN = "ceva_logged_in"  # the session key; one browser tab session, gone when it closes
MAX_TRIES = 5  # wrong passwords (all sessions together) ...
WINDOW = 60.0  # ... within this many seconds lock the login for the rest of the window
DELAY = 1.0  # seconds every wrong password waits, which slows down guessing


@st.cache_resource
def _failures() -> list:
    """Times (time.monotonic) of the wrong passwords of all sessions of this server process."""
    return []


def password() -> str:
    """The password of this server, or an empty string on a laptop."""
    return os.environ.get(PASSWORD_ENV) or ""


def listens_on_network() -> bool:
    """True unless Streamlit was told a loopback address (127.0.0.1, ::1, localhost).

    An address that was never set counts as a network address: Streamlit then listens on every
    interface. apps/launch.py always sets the address, so only a start that skips it (for
    example "streamlit run" typed by hand) lands here, and that must fail closed.
    """
    address = (st.get_option("server.address") or "").strip()
    return not is_loopback(address)


def locked() -> bool:
    """True after MAX_TRIES wrong passwords within WINDOW seconds (old ones are forgotten)."""
    now = time.monotonic()
    failures = _failures()
    failures[:] = [t for t in failures if now - t < WINDOW]
    return len(failures) >= MAX_TRIES


def check(typed: str, expected: str) -> bool:
    """True when the typed password is the right one; compared in constant time."""
    # surrogatepass: a password with a byte that is not UTF-8 (Linux keeps it as a lone surrogate)
    # must not make every login raise an error that shows the character to the visitor
    return hmac.compare_digest(
        typed.encode("utf-8", "surrogatepass"), expected.encode("utf-8", "surrogatepass")
    )


def gate() -> None:
    """Stop the page (st.stop) until the right password is typed; do nothing on a laptop.

    Call it first, before anything of the page is drawn.
    """
    expected = password()
    if not expected:
        if listens_on_network():  # never serve ticket text on a network address without a password
            st.error(
                "This page may be open to the network, so it needs a password. Start it with "
                f"ceva-app (it keeps the page on 127.0.0.1), or set {PASSWORD_ENV} in the "
                "platform and restart the page.",
                icon=":material/lock:",
            )
            st.stop()
        return
    if st.session_state.get(LOGGED_IN):
        st.sidebar.button("Log out", on_click=st.session_state.pop, args=(LOGGED_IN, None))
        return

    st.title("CEVA ticket helper")
    with st.form("login"):
        typed = st.text_input("Password", type="password")
        sent = st.form_submit_button("Log in", type="primary")
    if sent:
        if locked():
            st.error(
                "Too many wrong passwords. Wait a minute and try again.", icon=":material/lock:"
            )
        elif check(typed, expected):
            st.session_state[LOGGED_IN] = True
            st.rerun()
        else:
            _failures().append(time.monotonic())
            time.sleep(DELAY)
            st.error("Wrong password.", icon=":material/lock:")
    st.stop()

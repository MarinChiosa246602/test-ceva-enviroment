"""Start the two Streamlit pages of the helper: uv run ceva-app and uv run ceva-topdesk-page.

Streamlit runs a page from a file path, not from a module name. These commands find the page
file inside the package and start Streamlit on it in this Python, always with the three safe
options built in:

    --server.address 127.0.0.1         the page answers on this laptop only
    --browser.gatherUsageStats false   Streamlit sends no usage statistics
    --server.headless true             Streamlit asks no questions and opens no browser itself

Other Streamlit options are passed on, for example: uv run ceva-app --server.port 8502
An option --server.address is refused (exit code 4): the address is never set on the command line.

On a server (a container on a cluster) the address 127.0.0.1 means "only this container", so
nothing outside could reach the page. There, and only there, the address comes from the
environment variable CEVA_SERVER_ADDRESS (for example 0.0.0.0). The default stays 127.0.0.1, so
a laptop is safe without any setting. The page shows CEVA ticket text, so any address other than
a loopback address needs a password: set CEVA_APP_PASSWORD (in the platform, never in the
repository). Without it the page does not start (exit code 5). The pages ask for that password
before they show anything (apps/login.py).

The same commands without the ceva-*.exe launchers of the environment:

    uv run python -m ceva_helper.apps.launch app
    uv run python -m ceva_helper.apps.launch topdesk-page
"""

import ipaddress
import os
import sys
from importlib.resources import as_file, files

ADDRESS_ENV = "CEVA_SERVER_ADDRESS"  # where the page listens; default: this machine only
PASSWORD_ENV = "CEVA_APP_PASSWORD"  # noqa: S105  (the NAME of the variable, not a password)
DEFAULT_ADDRESS = "127.0.0.1"


def safe_options(address=DEFAULT_ADDRESS):
    """The options that are always passed to Streamlit: the address and two quiet ones."""
    return (
        "--server.address",
        address,
        "--browser.gatherUsageStats",
        "false",
        "--server.headless",
        "true",
    )


SAFE = safe_options()
# command name -> (page file inside ceva_helper/apps, what the page is)
PAGES = {
    "app": ("agent_card.py", "the agent card on the simulated TOPdesk (steps 1 to 7)"),
    "topdesk-page": (
        "topdesk_page.py",
        "the TOPdesk-style read-only page (test tickets read with GET requests only)",
    ),
}
REFUSED = (
    4  # the exit code for a --server.address option or a CEVA_SERVER_ADDRESS that is no address
)
NO_PASSWORD = 5  # the exit code for a network address without a password


def is_address(value):
    """True for an IP address (127.0.0.1, 0.0.0.0, ::) or the name localhost."""
    if value == "localhost":
        return True
    try:
        ipaddress.ip_address(value)
    except ValueError:
        return False
    return True


def is_loopback(address):
    """True when the address only answers on this machine (127.x.x.x, ::1, localhost)."""
    if address == "localhost":
        return True
    try:
        return ipaddress.ip_address(address).is_loopback
    except ValueError:
        return False  # not an address: never treated as safe


def usage(command):
    """The help text of one page command."""
    page, what = PAGES[command]
    return (
        f"usage: ceva-{command} [Streamlit options]\n\n"
        f"Start {what} on this laptop only.\n\n"
        "Streamlit runs with these options built in:\n"
        "  --server.address 127.0.0.1 --browser.gatherUsageStats false --server.headless true\n"
        "Other Streamlit options are passed on, for example --server.port 8502.\n"
        "An option --server.address is refused (exit code 4).\n\n"
        f"The page file: src/ceva_helper/apps/{page}\n"
    )


def start(command, argv=None):
    """Run 'streamlit run <page file> <safe options> <extra options>' in this Python.

    Returns the exit code. -h or --help prints the help and starts nothing.
    """
    extra = list(sys.argv[1:] if argv is None else argv)
    if any(arg in ("-h", "--help") for arg in extra):
        print(usage(command))
        return 0
    if any(arg.startswith("--server.address") for arg in extra):
        print(
            "The page runs on 127.0.0.1 unless the environment sets the address, so "
            f"--server.address is refused. On a server set {ADDRESS_ENV} instead.",
            file=sys.stderr,
        )
        return REFUSED
    address = (os.environ.get(ADDRESS_ENV) or "").strip() or DEFAULT_ADDRESS
    if not is_address(address):
        print(f"{ADDRESS_ENV} is not an IP address (for example 0.0.0.0).", file=sys.stderr)
        return REFUSED
    if not is_loopback(address) and not os.environ.get(PASSWORD_ENV):
        print(
            f"The page would listen on {address}, which other machines can reach, and it shows "
            f"CEVA ticket text. Set a password in {PASSWORD_ENV} (in the platform, not in the "
            f"repository), or leave {ADDRESS_ENV} out so the page stays on 127.0.0.1.",
            file=sys.stderr,
        )
        return NO_PASSWORD
    from streamlit.web import cli as stcli  # imported here, so --help stays fast

    page = PAGES[command][0]
    with as_file(files("ceva_helper.apps") / page) as path:
        sys.argv = ["streamlit", "run", str(path), *safe_options(address), *extra]
        return stcli.main()


def agent_card(argv=None):
    """ceva-app: the agent card on the simulated TOPdesk (apps/agent_card.py)."""
    return start("app", argv)


def topdesk_page(argv=None):
    """ceva-topdesk-page: the TOPdesk-style read-only page (apps/topdesk_page.py)."""
    return start("topdesk-page", argv)


def main(argv=None):
    """Start a page by name: python -m ceva_helper.apps.launch <app | topdesk-page> [options]."""
    args = list(sys.argv[1:] if argv is None else argv)
    if not args or args[0] not in PAGES:
        names = " | ".join(PAGES)
        print(f"usage: python -m ceva_helper.apps.launch <{names}> [Streamlit options]")
        print("  app            the same as uv run ceva-app")
        print("  topdesk-page   the same as uv run ceva-topdesk-page")
        return 0 if args and args[0] in ("-h", "--help") else REFUSED
    return start(args[0], args[1:])


if __name__ == "__main__":
    sys.exit(main())

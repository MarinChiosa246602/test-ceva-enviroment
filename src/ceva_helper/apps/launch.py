"""Start the two Streamlit pages of the helper: uv run ceva-app and uv run ceva-topdesk-page.

Streamlit runs a page from a file path, not from a module name. These commands find the page
file inside the package and start Streamlit on it in this Python, always with the three safe
options built in:

    --server.address 127.0.0.1         the page answers on this laptop only
    --browser.gatherUsageStats false   Streamlit sends no usage statistics
    --server.headless true             Streamlit asks no questions and opens no browser itself

Other Streamlit options are passed on, for example: uv run ceva-app --server.port 8502
An option --server.address is refused (exit code 4): the page always stays on this laptop.

The same commands without the ceva-*.exe launchers of the environment:

    uv run python -m ceva_helper.apps.launch app
    uv run python -m ceva_helper.apps.launch topdesk-page
"""

import sys
from importlib.resources import as_file, files

SAFE = (
    "--server.address",
    "127.0.0.1",
    "--browser.gatherUsageStats",
    "false",
    "--server.headless",
    "true",
)
# command name -> (page file inside ceva_helper/apps, what the page is)
PAGES = {
    "app": ("agent_card.py", "the agent card on the simulated TOPdesk (steps 1 to 7)"),
    "topdesk-page": (
        "topdesk_page.py",
        "the TOPdesk-style read-only page (test tickets read with GET requests only)",
    ),
}
REFUSED = 4  # the exit code for a --server.address option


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
            "The page always runs on 127.0.0.1 (this laptop only), so --server.address is refused.",
            file=sys.stderr,
        )
        return REFUSED
    from streamlit.web import cli as stcli  # imported here, so --help stays fast

    page = PAGES[command][0]
    with as_file(files("ceva_helper.apps") / page) as path:
        sys.argv = ["streamlit", "run", str(path), *SAFE, *extra]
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

"""The 13 commands of pyproject.toml: they exist, they import, --help works and starts nothing.

Also the launcher of the two pages: the safe Streamlit options are built in and an option
--server.address is refused. And how the code folder is found (settings.project_dir). Nothing
here reads data, starts a page or talks to Ollama.
"""

import ast
import builtins
import importlib
import io
import os
import socket
import sqlite3
import subprocess
import sys
import tomllib
from importlib import metadata
from pathlib import Path

import pytest

from ceva_helper.apps import launch
from ceva_helper.core import settings
from ceva_helper.core.settings import PACKAGE_DIR

ROOT = Path(__file__).resolve().parent.parent  # the code folder (the one with pyproject.toml)
COMMANDS = {
    "ceva-check-setup": "ceva_helper.commands.check_setup:main",
    "ceva-made-up-data": "ceva_helper.commands.make_made_up_data:main",
    "ceva-build": "ceva_helper.commands.build:main",
    "ceva-train": "ceva_helper.commands.train:main",
    "ceva-export-rules": "ceva_helper.commands.export_rules:main",
    "ceva-import-suppliers": "ceva_helper.commands.import_suppliers:main",
    "ceva-warehouse": "ceva_helper.lists.warehouses:main",
    "ceva-measure-speed": "ceva_helper.commands.measure_speed:main",
    "ceva-topdesk-test": "ceva_helper.topdesk.readonly_test:main",
    "ceva-fake-topdesk": "ceva_helper.topdesk.fake_server:main",
    "ceva-app": "ceva_helper.apps.launch:agent_card",
    "ceva-topdesk-page": "ceva_helper.apps.launch:topdesk_page",
    "ceva-monitor": "ceva_helper.commands.monitor:main",
}
# what each command prints when it really starts: never seen after --help
STARTED = {
    "ceva-check-setup": "SET-UP FINGERPRINT",
    "ceva-made-up-data": "Made-up data written",
    "ceva-build": "simulated TOPdesk:",
    "ceva-train": "Reading the simulated TOPdesk",
    "ceva-export-rules": "Rules written",
    "ceva-import-suppliers": "suppliers written",
    "ceva-warehouse": 'Locatie "',
    "ceva-measure-speed": "SPEED OF THE HELPER",
    "ceva-topdesk-test": "Step 1 of 7",
    "ceva-fake-topdesk": "Login name :",
    "ceva-app": "You can now view",
    "ceva-topdesk-page": "You can now view",
    "ceva-monitor": "Reading the simulated TOPdesk in",
}


def entry(command):
    """The function behind a command, found the way the launcher finds it."""
    module, func = COMMANDS[command].split(":")
    return getattr(importlib.import_module(module), func)


ENTRIES = {command: entry(command) for command in COMMANDS}  # imported once, before any test


@pytest.fixture
def no_work(monkeypatch):
    """Make every way to do work fail loudly: files, folders, databases, network, programs."""
    from streamlit.web import cli as stcli

    def refused(*args, **kwargs):
        raise AssertionError("--help must not do any work")

    monkeypatch.setattr(builtins, "open", refused)
    monkeypatch.setattr(io, "open", refused)
    monkeypatch.setattr(os, "mkdir", refused)
    monkeypatch.setattr(os, "makedirs", refused)
    monkeypatch.setattr(sqlite3, "connect", refused)
    monkeypatch.setattr(socket.socket, "connect", refused)
    monkeypatch.setattr(subprocess, "Popen", refused)
    monkeypatch.setattr(stcli, "main", refused)


# ---------------------------------------------------------------- the commands in pyproject.toml
def test_pyproject_lists_exactly_the_13_commands():
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert project["project"]["scripts"] == COMMANDS


def test_the_installed_commands_are_the_ones_in_pyproject():
    installed = {
        ep.name: ep.value
        for ep in metadata.entry_points(group="console_scripts")
        if ep.name.startswith("ceva-")
    }
    assert installed == COMMANDS


@pytest.mark.parametrize("command", list(COMMANDS))
def test_every_command_imports_and_runs_as_a_module_too(command):
    assert callable(ENTRIES[command])
    module = COMMANDS[command].split(":")[0]
    path = PACKAGE_DIR.parent.joinpath(*module.split(".")).with_suffix(".py")
    tree = ast.parse(path.read_text(encoding="utf-8"))
    mains = [
        node
        for node in tree.body
        if isinstance(node, ast.If) and "__main__" in ast.unparse(node.test)
    ]
    assert len(mains) == 1, f"{module} has no 'if __name__ == \"__main__\"' block"
    assert "sys.exit(main())" in ast.unparse(mains[0])  # python -m gives the same exit code


def test_every_main_takes_the_options_as_an_argument():
    for command, func in ENTRIES.items():
        assert list(func.__code__.co_varnames[: func.__code__.co_argcount]) == ["argv"], command


# ---------------------------------------------------------------- where the code folder is found
def test_the_code_folder_is_found_from_the_package_file():
    assert settings.project_dir() == ROOT  # from any folder: the search starts at the package
    assert settings.PROJECT_DIR == ROOT


def test_the_code_folder_is_the_nearest_folder_upwards_with_a_pyproject(tmp_path):
    (tmp_path / "pyproject.toml").write_text("", encoding="utf-8")
    inner = tmp_path / "a" / "b"
    inner.mkdir(parents=True)
    assert settings.project_dir(inner) == tmp_path.resolve()
    assert settings.project_dir(tmp_path) == tmp_path.resolve()


def test_without_a_pyproject_above_it_the_start_folder_itself_is_used(tmp_path):
    start = tmp_path / "a" / "b"
    start.mkdir(parents=True)
    if any((folder / "pyproject.toml").is_file() for folder in start.resolve().parents):
        pytest.skip("a folder above the temporary folder holds a pyproject.toml")
    assert settings.project_dir(start) == start.resolve()


# ---------------------------------------------------------------- --help starts nothing
@pytest.mark.parametrize("command", list(COMMANDS))
def test_help_prints_the_usage_and_does_no_work(command, no_work, capsys):
    try:
        code = ENTRIES[command](["--help"])
    except SystemExit as stop:  # argparse ends --help with exit code 0
        code = stop.code
    out = capsys.readouterr().out
    assert code == 0
    assert out.startswith("usage: ") and command in out.splitlines()[0]
    assert STARTED[command] not in out


@pytest.mark.parametrize(
    "module",
    ["ceva_helper.lists.warehouses", "ceva_helper.topdesk.fake_server", "ceva_helper.apps.launch"],
)
def test_help_works_as_python_dash_m_in_another_folder(module, tmp_path):
    env = dict(
        os.environ,
        CEVA_DATA_DIR=str(tmp_path / "data"),
        OLLAMA_URL="http://127.0.0.1:9",
        PYTHONDONTWRITEBYTECODE="1",
    )
    done = subprocess.run(  # noqa: S603  (our own interpreter and our own module)
        [sys.executable, "-m", module, "--help"],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert done.returncode == 0, done.stderr[-500:]
    assert "usage: " in done.stdout
    assert list(tmp_path.iterdir()) == []  # nothing was made, not even the data folder


# ---------------------------------------------------------------- the launcher of the pages
@pytest.mark.parametrize(
    ("start", "page"),
    [(launch.agent_card, "agent_card.py"), (launch.topdesk_page, "topdesk_page.py")],
)
def test_the_launcher_builds_in_the_safe_options_and_passes_the_rest_on(start, page, monkeypatch):
    from streamlit.web import cli as stcli

    seen = {}

    def fake_streamlit():
        seen["argv"] = list(sys.argv)
        return 0

    monkeypatch.setattr(sys, "argv", ["ceva-app"])  # put back after the test
    monkeypatch.setattr(stcli, "main", fake_streamlit)
    assert start(["--server.port", "8502"]) == 0
    argv = seen["argv"]
    assert argv[:2] == ["streamlit", "run"]
    assert Path(argv[2]) == PACKAGE_DIR / "apps" / page
    assert argv[3:9] == [
        "--server.address",
        "127.0.0.1",
        "--browser.gatherUsageStats",
        "false",
        "--server.headless",
        "true",
    ]
    assert argv[9:] == ["--server.port", "8502"]


@pytest.mark.parametrize(
    "option",
    [
        ["--server.address", "0.0.0.0"],  # noqa: S104  (the address that must be refused)
        ["--server.address=0.0.0.0"],
        ["--server.port", "8502", "--server.address", "127.0.0.1"],
    ],
)
@pytest.mark.parametrize("start", [launch.agent_card, launch.topdesk_page])
def test_the_launcher_refuses_any_server_address(start, option, no_work, capsys):
    assert start(option) == 4
    assert "127.0.0.1" in capsys.readouterr().err


def test_the_launcher_as_a_module_names_the_page(no_work, capsys):
    assert launch.main([]) == 4  # no page named
    assert launch.main(["no-such-page"]) == 4
    assert launch.main(["--help"]) == 0
    assert launch.main(["app", "--help"]) == 0
    assert "usage: ceva-app" in capsys.readouterr().out
    assert launch.main(["topdesk-page", "--server.address", "0.0.0.0"]) == 4  # noqa: S104


# ---------------------------------------------------------------- the address on a server
@pytest.fixture
def streamlit_calls(monkeypatch):
    """Replace Streamlit's main by a function that only records the command line it was given."""
    from streamlit.web import cli as stcli

    seen = {}

    def fake_streamlit():
        seen["argv"] = list(sys.argv)
        return 0

    monkeypatch.setattr(sys, "argv", ["ceva-app"])  # put back after the test
    monkeypatch.setattr(stcli, "main", fake_streamlit)
    return seen


def test_a_server_sets_the_address_in_the_environment_and_needs_a_password(
    streamlit_calls, monkeypatch
):
    monkeypatch.setenv("CEVA_SERVER_ADDRESS", "0.0.0.0")  # noqa: S104  (the server address)
    monkeypatch.setenv("CEVA_APP_PASSWORD", "a-test-password")
    assert launch.agent_card(["--server.port", "8501"]) == 0
    argv = streamlit_calls["argv"]
    assert argv[3:5] == ["--server.address", "0.0.0.0"]  # noqa: S104
    assert argv[5:9] == ["--browser.gatherUsageStats", "false", "--server.headless", "true"]
    assert argv[9:] == ["--server.port", "8501"]


@pytest.mark.parametrize("address", ["0.0.0.0", "::", "192.168.1.20"])  # noqa: S104
def test_a_network_address_without_a_password_does_not_start(
    address, streamlit_calls, monkeypatch, capsys
):
    monkeypatch.setenv("CEVA_SERVER_ADDRESS", address)
    monkeypatch.delenv("CEVA_APP_PASSWORD", raising=False)
    assert launch.agent_card([]) == 5
    assert "argv" not in streamlit_calls  # Streamlit was never started
    err = capsys.readouterr().err
    assert "CEVA_APP_PASSWORD" in err and address in err

    monkeypatch.setenv("CEVA_APP_PASSWORD", "")  # an empty password is no password
    assert launch.topdesk_page([]) == 5
    assert "argv" not in streamlit_calls


@pytest.mark.parametrize("address", ["127.0.0.1", "127.0.0.2", "::1", "localhost", "  "])
def test_a_loopback_address_or_none_stays_on_this_machine_without_a_password(
    address, streamlit_calls, monkeypatch
):
    monkeypatch.setenv("CEVA_SERVER_ADDRESS", address)
    monkeypatch.delenv("CEVA_APP_PASSWORD", raising=False)
    assert launch.agent_card([]) == 0
    assert streamlit_calls["argv"][4] == (address.strip() or "127.0.0.1")


@pytest.mark.parametrize("address", ["everywhere", "0.0.0", "example.com", "0.0.0.0/0"])
def test_an_address_that_is_not_an_ip_address_is_refused(
    address, streamlit_calls, monkeypatch, capsys
):
    monkeypatch.setenv("CEVA_SERVER_ADDRESS", address)
    monkeypatch.setenv("CEVA_APP_PASSWORD", "a-test-password")
    assert launch.agent_card([]) == 4
    assert "argv" not in streamlit_calls
    assert "CEVA_SERVER_ADDRESS" in capsys.readouterr().err


def test_the_command_line_still_cannot_set_the_address_even_on_a_server(
    streamlit_calls, monkeypatch
):
    monkeypatch.setenv("CEVA_SERVER_ADDRESS", "0.0.0.0")  # noqa: S104
    monkeypatch.setenv("CEVA_APP_PASSWORD", "a-test-password")
    assert launch.agent_card(["--server.address", "10.0.0.5"]) == 4
    assert "argv" not in streamlit_calls


@pytest.mark.parametrize(
    ("address", "loopback"),
    [
        ("127.0.0.1", True),
        ("127.5.5.5", True),
        ("::1", True),
        ("localhost", True),
        ("0.0.0.0", False),  # noqa: S104
        ("::", False),
        ("10.1.2.3", False),
        ("not-an-address", False),
        ("", False),
    ],
)
def test_which_addresses_stay_on_this_machine(address, loopback):
    assert launch.is_loopback(address) is loopback

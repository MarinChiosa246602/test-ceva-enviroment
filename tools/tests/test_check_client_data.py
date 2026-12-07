"""Tests of tools/check_client_data.py, on made-up files in a temporary git repository."""

import importlib.util
import json
import subprocess
from pathlib import Path

import pytest

# Load the check from its file, so the tests do not depend on the import path settings.
GUARD_FILE = Path(__file__).resolve().parents[1] / "check_client_data.py"
SPEC = importlib.util.spec_from_file_location("check_client_data", GUARD_FILE)
guard = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(guard)

# Made-up supplier entries. They must never appear in what the check prints.
MADE_UP_NUMBER = "990001-r"
MADE_UP_NAME = "Made-up Lamps Trading BV"

# The shape of the empty supplier list on GitHub: a comment, a docstring that names
# SUPPLIERS (as text only), and the empty dictionary.
EMPTY_LIST = '''# Empty in this package: fill it with uv run ceva-import-suppliers (see below).
"""Made-up docstring. While SUPPLIERS is empty, the helper reads the list file instead."""

SUPPLIERS = {}
'''

FILLED_LIST = f'''"""Made-up filled list."""

# fmt: off
SUPPLIERS = {{
    {MADE_UP_NUMBER!r}: {MADE_UP_NAME!r},
    "990002": "Made-up Garden Tools",
}}
# fmt: on
'''


def git(repo, *args):
    subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True)


@pytest.fixture
def repo(tmp_path):
    """An empty git repository with one harmless tracked file."""
    root = tmp_path / "repo"
    root.mkdir()
    git(root, "init", "-q")
    write(root, "README.md", "Made-up repository for the client-data check.\n")
    git(root, "add", "-A")
    return root


def write(root, path, text):
    target = root / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8", newline="\n")
    return target


def notebook(cells):
    return json.dumps({"cells": cells, "metadata": {}, "nbformat": 4, "nbformat_minor": 5})


def code_cell(outputs=None, execution_count=None):
    return {
        "cell_type": "code",
        "execution_count": execution_count,
        "metadata": {},
        "outputs": outputs or [],
        "source": ["print('made-up')"],
    }


def run(root, capsys):
    code = guard.main(["--root", str(root)])
    out = capsys.readouterr().out
    return code, out


def test_clean_repository_passes(repo, capsys):
    code, out = run(repo, capsys)
    assert code == 0
    assert "OK: no client data found." in out
    assert "Client-data check on 1 tracked file\n" in out


@pytest.mark.parametrize(
    "name",
    [
        "export.xlsx",
        "EXPORT.XLSX",
        "tickets.csv",
        "mail.parquet",
        "model.joblib",
        "store.sqlite",
        "drafts.jsonl",
        "vectors.npz",
        "bundle.pkl",
        "old.xls",
        "local.db",
        "tickets.csv.gz",
        "vectors.npy",
        "model.safetensors",
        "model.gguf",
        "weights.pt",
        "table.ods",
        "mail.msg",
        "mail.eml",
        "export.zip",
        "tickets.csv.tar.gz",
        "backup.7z",
    ],
)
def test_tracked_data_file_fails(repo, capsys, name):
    write(repo, f"research/{name}", "made-up secret cell value\n")
    git(repo, "add", "-A", "--force")
    code, out = run(repo, capsys)
    assert code == 1
    assert f"data file or archive that is not on the allow-list: research/{name}" in out
    assert "made-up secret cell value" not in out


def test_untracked_data_file_is_not_checked(repo, capsys):
    write(repo, "notes.csv", "made-up\n")
    code, out = run(repo, capsys)
    assert code == 0
    assert "0 tracked" in out


def test_allow_listed_data_file_passes(repo, capsys, monkeypatch):
    monkeypatch.setattr(guard, "ALLOWED_DATA_FILES", {"docs/made_up_plan.xlsx": "made-up test"})
    write(repo, "docs/made_up_plan.xlsx", "made-up\n")
    git(repo, "add", "-A", "--force")
    code, out = run(repo, capsys)
    assert code == 0
    assert "1 tracked, 1 on the allow-list, 0 blocked" in out


def test_allow_list_entry_that_is_gone_is_only_a_note(repo, capsys, monkeypatch):
    monkeypatch.setattr(guard, "ALLOWED_DATA_FILES", {"docs/gone.xlsx": "made-up test"})
    code, out = run(repo, capsys)
    assert code == 0
    assert "note: allow-list entry no longer tracked: docs/gone.xlsx" in out


def test_other_extensions_are_not_data_files():
    for path in ["a.py", "b.md", "c.json", "d.yaml", "e.pdf", "f.docx", "Daily stand-up 1.md"]:
        assert not guard.is_data_file(path)
    # an archive is blocked even without a data extension inside its name
    assert guard.is_data_file("x.csv.zip")
    assert guard.is_data_file("x.zip")


def test_the_promised_extensions_are_blocked():
    promised = {".xlsx", ".xls", ".csv", ".parquet", ".sqlite", ".db", ".jsonl", ".npz"}
    promised |= {".joblib", ".pkl", ".npy", ".h5", ".pt", ".pth", ".onnx", ".safetensors"}
    promised |= {".gguf", ".ods", ".msg", ".eml"}
    assert promised <= guard.DATA_EXTENSIONS
    assert {".zip", ".7z", ".tar", ".gz"} <= guard.ARCHIVE_EXTENSIONS


def test_allow_list_has_reasons_and_no_package_files():
    for path, reason in guard.ALLOWED_DATA_FILES.items():
        assert reason.strip()
        assert not path.startswith("src/")
        assert guard.is_data_file(path)


def test_clean_notebook_passes(repo, capsys):
    write(repo, "research/notebooks/a.ipynb", notebook([code_cell()]))
    git(repo, "add", "-A")
    code, out = run(repo, capsys)
    assert code == 0
    assert "notebooks: 1 tracked, 0 blocked" in out


def test_notebook_with_outputs_fails(repo, capsys):
    output = {"output_type": "stream", "name": "stdout", "text": ["made-up ticket text\n"]}
    write(repo, "a.ipynb", notebook([code_cell([output], 3), code_cell()]))
    git(repo, "add", "-A")
    code, out = run(repo, capsys)
    assert code == 1
    assert "notebook with outputs: a.ipynb (1 code cell with outputs, 1 with" in out
    assert "made-up ticket text" not in out


def test_notebook_with_only_an_execution_count_fails(repo, capsys):
    write(repo, "a.ipynb", notebook([code_cell(execution_count=1)]))
    git(repo, "add", "-A")
    code, out = run(repo, capsys)
    assert code == 1
    assert "0 code cells with outputs, 1 with an execution count" in out


def test_notebook_with_a_pasted_picture_fails(repo, capsys):
    cell = {
        "cell_type": "markdown",
        "metadata": {},
        "source": ["![x](attachment:x.png)"],
        "attachments": {"x.png": {"image/png": "bWFkZS11cA=="}},
    }
    write(repo, "a.ipynb", notebook([cell]))
    git(repo, "add", "-A")
    code, out = run(repo, capsys)
    assert code == 1
    assert "1 cell with attachments" in out


def test_broken_notebook_fails(repo, capsys):
    write(repo, "a.ipynb", "{not json")
    git(repo, "add", "-A")
    code, out = run(repo, capsys)
    assert code == 1
    assert "notebook that cannot be checked: a.ipynb (not valid JSON)" in out


def test_staged_notebook_is_what_counts(repo, capsys):
    path = write(repo, "a.ipynb", notebook([code_cell(execution_count=2)]))
    git(repo, "add", "-A")
    path.write_text(notebook([code_cell()]), encoding="utf-8")  # cleared, but not staged
    code, _ = run(repo, capsys)
    assert code == 1


def test_empty_supplier_list_passes(repo, capsys):
    write(repo, guard.SUPPLIER_LIST, EMPTY_LIST)
    git(repo, "add", "-A")
    code, out = run(repo, capsys)
    assert code == 0
    assert "supplier lists: 1 copy checked, 0 blocked" in out


def test_filled_supplier_list_fails_and_prints_no_value(repo, capsys):
    write(repo, guard.SUPPLIER_LIST, FILLED_LIST)
    git(repo, "add", "-A")
    code, out = run(repo, capsys)
    assert code == 1
    assert f"filled supplier list: {guard.SUPPLIER_LIST}, in the next commit (2 entries)" in out
    assert MADE_UP_NAME not in out
    assert MADE_UP_NUMBER not in out
    assert "990002" not in out


def test_filled_working_copy_fails_even_when_the_commit_is_empty(repo, capsys):
    path = write(repo, guard.SUPPLIER_LIST, EMPTY_LIST)
    git(repo, "add", "-A")
    path.write_text(FILLED_LIST, encoding="utf-8")
    code, out = run(repo, capsys)
    assert code == 1
    assert "in your working copy (2 entries)" in out
    assert "in the next commit" not in out
    assert MADE_UP_NAME not in out


def test_untracked_filled_supplier_list_fails(repo, capsys):
    write(repo, guard.SUPPLIER_LIST, FILLED_LIST)
    code, out = run(repo, capsys)
    assert code == 1
    assert "in your working copy (2 entries)" in out


def test_windows_line_ends_count_as_the_same_file(repo, capsys):
    path = write(repo, guard.SUPPLIER_LIST, EMPTY_LIST)
    git(repo, "add", "-A")
    path.write_bytes(EMPTY_LIST.replace("\n", "\r\n").encode("utf-8"))
    code, out = run(repo, capsys)
    assert code == 0
    assert "supplier lists: 1 copy checked" in out


def test_supplier_list_in_another_folder_is_checked(repo, capsys):
    write(repo, "helper/suppliers.py", FILLED_LIST)
    git(repo, "add", "-A")
    code, out = run(repo, capsys)
    assert code == 1
    assert "filled supplier list: helper/suppliers.py" in out


def test_filled_list_with_another_python_name_fails(repo, capsys):
    write(repo, "src/ceva_helper/lists/suppliers_filled.py", FILLED_LIST)
    git(repo, "add", "-A")
    code, out = run(repo, capsys)
    assert code == 1
    assert "filled supplier list: src/ceva_helper/lists/suppliers_filled.py" in out
    assert MADE_UP_NAME not in out


def test_filled_dictionary_in_any_python_file_fails(repo, capsys):
    write(repo, "research/lookup.py", f"SUPPLIERS = {{{MADE_UP_NUMBER!r}: {MADE_UP_NAME!r}}}\n")
    git(repo, "add", "-A")
    code, out = run(repo, capsys)
    assert code == 1
    assert "SUPPLIERS dictionary with entries in another file: research/lookup.py (1 entry)" in out
    assert MADE_UP_NAME not in out
    assert MADE_UP_NUMBER not in out


def test_code_that_only_builds_suppliers_passes(repo, capsys):
    # the shapes in our own code: a set read from a file, a made-up table for a test
    write(repo, "research/quality.py", "SUPPLIERS = set(load_ids())\n")
    write(repo, "tests/test_x.py", "SUPPLIERS = make_frame({'Supplier': ['made-up']})\n")
    write(repo, "research/empty.py", "SUPPLIERS = {}\n")
    git(repo, "add", "-A")
    code, out = run(repo, capsys)
    assert code == 0
    assert "lists under other names: 3 Python files that name SUPPLIERS, 0 files" in out


def test_file_named_like_a_supplier_list_fails(repo, capsys):
    write(repo, "docs/Suppliers export.json", '{"990001-r": "made-up"}\n')
    git(repo, "add", "-A")
    code, out = run(repo, capsys)
    assert code == 1
    assert "file named like a supplier list: docs/Suppliers export.json" in out
    assert "990001-r" not in out


@pytest.mark.parametrize(
    ("text", "entries"),
    [
        (EMPTY_LIST, 0),
        ("SUPPLIERS = dict()\n", 0),
        ("SUPPLIERS: dict[str, str] = {}\n", 0),
        (FILLED_LIST, 2),
    ],
)
def test_supplier_entries_counts(text, entries):
    assert guard.supplier_entries(text) == entries


@pytest.mark.parametrize(
    ("text", "reason"),
    [
        ("SUPPLIERS = load()\n", "not written as a plain dictionary"),
        ("SUPPLIERS = dict(a='made-up')\n", "not written as a plain dictionary"),
        ("SUPPLIERS = {}\nSUPPLIERS['1'] = 'made-up'\n", "used or changed after it is set"),
        ("SUPPLIERS = {}\nSUPPLIERS.update(OTHER)\n", "used or changed after it is set"),
        ("SUPPLIERS = {**OTHER}\n", "pulls in entries with"),
        ("SUPPLIERS = {}\nSUPPLIERS = {}\n", "set more than once"),
        ("OTHER = {}\n", "no line SUPPLIERS"),
        ("SUPPLIERS = {\n", "not valid Python"),
    ],
)
def test_supplier_lists_that_cannot_be_checked(text, reason):
    with pytest.raises(ValueError, match=reason):
        guard.supplier_entries(text)


def test_unreadable_supplier_list_fails_the_check(repo, capsys):
    write(repo, guard.SUPPLIER_LIST, "SUPPLIERS = load_from_somewhere()\n")
    git(repo, "add", "-A")
    code, out = run(repo, capsys)
    assert code == 1
    assert "supplier list that cannot be checked" in out


def test_outside_a_repository_returns_2(tmp_path, capsys, monkeypatch):
    folder = tmp_path / "not_a_repo"
    folder.mkdir()
    # git must not find a repository in a folder above the temporary folder
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path))
    code, out = run(folder, capsys)
    assert code == 2
    assert "could not run" in out


def test_problems_are_counted_together(repo, capsys):
    write(repo, "a.csv", "made-up\n")
    write(repo, "a.ipynb", notebook([code_cell(execution_count=1)]))
    write(repo, guard.SUPPLIER_LIST, FILLED_LIST)
    git(repo, "add", "-A", "--force")
    code, out = run(repo, capsys)
    assert code == 1
    assert "FAILED: 3 problems." in out

"""Stop client data from reaching GitHub.

Run it from anywhere inside the repository:

    uv run python tools/check_client_data.py

It looks at the files git tracks (what the next commit holds), plus the working copy
of the supplier list, and it fails (exit code 1) when it finds:

1. a supplier list (a .py file whose name starts with "suppliers") whose SUPPLIERS
   dictionary is not empty;
2. a filled list under another name: any other tracked Python file that sets a SUPPLIERS
   dictionary with entries at the top level, or any other tracked file whose name starts
   with "suppliers" (for example suppliers.json);
3. a data file, found by its extension (.xlsx, .csv, .parquet and so on), or an archive
   (.zip, .gz and so on, because the check cannot look inside), that is not on the
   allow-list below;
4. a notebook with outputs, execution counts or pasted attachments.

It prints counts and file paths only, never a value from inside a file. Exit code 0 means
nothing was found, 2 means the check could not run (for example: not inside a git
repository). The rules behind it are in docs/decisions/0004-client-data-rules.md.

The check only uses the Python standard library and git, so it also runs before
"uv sync" and in the pre-commit hook.
"""

import argparse
import ast
import json
import subprocess
import sys
from pathlib import Path, PurePosixPath

# The supplier list of the helper. On GitHub it is always the empty file (SUPPLIERS = {}).
# The filled list is made on a laptop with "uv run ceva-import-suppliers" and stays there.
SUPPLIER_LIST = "src/ceva_helper/lists/suppliers.py"

# Extensions of files that hold tables, databases, saved emails, vectors or trained models.
# Any tracked file with one of these extensions fails the check, unless its exact path is
# on the allow-list.
DATA_EXTENSIONS = frozenset(
    {
        ".ckpt",
        ".csv",
        ".db",
        ".eml",
        ".feather",
        ".gguf",
        ".h5",
        ".hdf5",
        ".joblib",
        ".jsonl",
        ".mbox",
        ".msg",
        ".npy",
        ".npz",
        ".ods",
        ".onnx",
        ".parquet",
        ".pickle",
        ".pkl",
        ".pst",
        ".pt",
        ".pth",
        ".safetensors",
        ".sqlite",
        ".sqlite3",
        ".tsv",
        ".xls",
        ".xlsm",
        ".xlsx",
    }
)

# An archive can hold anything and the check cannot look inside it, so every archive counts
# as a data file: export.zip as much as tickets.csv.gz.
ARCHIVE_EXTENSIONS = frozenset({".7z", ".bz2", ".gz", ".rar", ".tar", ".tgz", ".xz", ".zip"})

# Exact paths of tracked data files that are allowed, each with the reason. Only our own
# files or made-up files belong here, never anything that came from CEVA. A new entry
# goes in the same pull request as the file, so the reviewer sees both.
ALLOWED_DATA_FILES = {
    "docs/deliverables/SSA_Risk_Log_Proposed.xlsx": (
        "our own risk log, a hand-in we wrote ourselves; it holds no ticket data"
    ),
}


class CheckError(Exception):
    """The check cannot run, for example because git is missing or this is not a repository."""


def git(root, *args, nothing_found_ok=False):
    """Run one git command in root and return its output as bytes.

    With nothing_found_ok, exit code 1 (git grep found nothing) gives empty output.

    Raises:
        CheckError: when git is missing or the command fails.
    """
    try:
        # git is the only program this check starts; the arguments are fixed or come from git.
        done = subprocess.run(  # noqa: S603
            ["git", *args],  # noqa: S607
            cwd=root,
            capture_output=True,
            check=False,
        )
    except OSError as error:
        raise CheckError(f"git could not start ({error.__class__.__name__})") from None
    if nothing_found_ok and done.returncode == 1:
        return b""
    if done.returncode != 0:
        raise CheckError(f"git {args[0]} failed (exit code {done.returncode})")
    return done.stdout


def plural(count, word, words=None):
    """The count with the right form of the word: '1 file', '2 files'."""
    return f"{count} {word if count == 1 else (words or word + 's')}"


def repo_root(start):
    """The top folder of the git repository that holds start."""
    out = git(start, "rev-parse", "--show-toplevel")
    return Path(out.decode("utf-8", "surrogateescape").strip())


def tracked_files(root):
    """Every path in the git index (the next commit), with forward slashes."""
    out = git(root, "ls-files", "-z", "--cached")
    paths = out.decode("utf-8", "surrogateescape").split("\0")
    return sorted({path for path in paths if path})


def index_text(root, path):
    """The text of a tracked file as the git index holds it, or None when git has no copy."""
    try:
        return git(root, "cat-file", "blob", f":{path}").decode("utf-8", "replace")
    except CheckError:
        return None


def python_files_naming(root, word):
    """Tracked .py files whose copy in the index holds word (one git grep over the index)."""
    out = git(
        root, "grep", "--cached", "-l", "-z", "-F", "-e", word, "--", "*.py", nothing_found_ok=True
    )
    return sorted({path for path in out.decode("utf-8", "surrogateescape").split("\0") if path})


def is_data_file(path):
    """True when the file name ends in a data extension or an archive extension."""
    suffix = PurePosixPath(path).suffix.lower()
    return suffix in DATA_EXTENSIONS or suffix in ARCHIVE_EXTENSIONS


def is_supplier_list(path):
    """True for a Python file whose name starts with 'suppliers' (suppliers.py, suppliers_2.py)."""
    name = PurePosixPath(path).name.lower()
    return name.startswith("suppliers") and name.endswith(".py")


def named_like_supplier_list(path):
    """True for any other file whose name starts with 'suppliers' (suppliers.json, suppliers.pyc)."""
    name = PurePosixPath(path).name.lower()
    return name.startswith("suppliers") and not name.endswith(".py")


def sets_suppliers(node):
    """True for a top-level line SUPPLIERS = ... or SUPPLIERS: <type> = ..."""
    if isinstance(node, ast.Assign):
        return any(
            isinstance(target, ast.Name) and target.id == "SUPPLIERS" for target in node.targets
        )
    return (
        isinstance(node, ast.AnnAssign)
        and isinstance(node.target, ast.Name)
        and node.target.id == "SUPPLIERS"
        and node.value is not None
    )


def parse(source):
    """The parse tree of a Python text (a byte order mark at the start is allowed)."""
    return ast.parse(source.lstrip("\ufeff"))


def supplier_entries(source):
    """Count the entries of the SUPPLIERS dictionary in a supplier list, without running it.

    Only a plain dictionary written in the file can be checked: SUPPLIERS = {...} or
    SUPPLIERS = dict(). Anything else cannot be checked, so it fails.

    Raises:
        ValueError: when the file cannot be checked. The message never holds a value.
    """
    try:
        tree = parse(source)
    except SyntaxError as error:
        raise ValueError(f"not valid Python (line {error.lineno})") from None
    values = [node.value for node in tree.body if sets_suppliers(node)]
    if not values:
        raise ValueError("no line SUPPLIERS = {...} found")
    if len(values) > 1:
        raise ValueError("SUPPLIERS is set more than once")
    names = [node for node in ast.walk(tree) if isinstance(node, ast.Name)]
    if sum(1 for node in names if node.id == "SUPPLIERS") > 1:
        raise ValueError("SUPPLIERS is used or changed after it is set")
    value = values[0]
    if isinstance(value, ast.Dict):
        if any(key is None for key in value.keys):
            raise ValueError("SUPPLIERS pulls in entries with **")
        return len(value.keys)
    if (
        isinstance(value, ast.Call)
        and isinstance(value.func, ast.Name)
        and value.func.id == "dict"
        and not value.args
        and not value.keywords
    ):
        return 0
    raise ValueError("SUPPLIERS is not written as a plain dictionary")


def written_entries(value):
    """Entries of a dictionary written out in the file ({...} or dict(...)); None for other code."""
    if isinstance(value, ast.Dict):
        return len(value.keys)
    if isinstance(value, ast.Call) and isinstance(value.func, ast.Name) and value.func.id == "dict":
        return len(value.args) + len(value.keywords)
    return None


def notebook_counts(text):
    """Count code cells with outputs, with an execution count, and cells with attachments.

    Raises:
        ValueError: when the notebook is not valid JSON or has no list of cells.
    """
    try:
        notebook = json.loads(text)
    except json.JSONDecodeError:
        raise ValueError("not valid JSON") from None
    if not isinstance(notebook, dict):
        raise ValueError("not a notebook")
    cells = notebook.get("cells")
    if cells is None:  # the old notebook format keeps its cells in worksheets
        cells = [
            cell
            for sheet in notebook.get("worksheets", [])
            if isinstance(sheet, dict)
            for cell in sheet.get("cells", [])
        ]
    if not isinstance(cells, list):
        raise ValueError("no list of cells")
    code = [cell for cell in cells if isinstance(cell, dict) and cell.get("cell_type") == "code"]
    with_outputs = sum(1 for cell in code if cell.get("outputs"))
    with_count = sum(
        1 for cell in code if cell.get("execution_count", cell.get("prompt_number")) is not None
    )
    with_attachments = sum(
        1 for cell in cells if isinstance(cell, dict) and cell.get("attachments")
    )
    return with_outputs, with_count, with_attachments


def same_text(first, second):
    """True when two texts are equal apart from Windows or Unix line ends."""
    return first.replace("\r\n", "\n") == second.replace("\r\n", "\n")


def check_supplier_lists(root, tracked, problems):
    """Check every supplier list: the copy in the next commit and the working copy.

    Returns the number of copies checked. Problems are added to the list.
    """
    candidates = {path for path in tracked if is_supplier_list(path)}
    if (root / SUPPLIER_LIST).is_file():
        candidates.add(SUPPLIER_LIST)
    checked = 0
    for path in sorted(candidates):
        copies = []
        staged = index_text(root, path) if path in tracked else None
        if staged is not None:
            copies.append(("in the next commit", staged))
        local = root / path
        if local.is_file():
            text = local.read_text(encoding="utf-8", errors="replace")
            if staged is None or not same_text(text, staged):
                copies.append(("in your working copy", text))
        for where, text in copies:
            checked += 1
            try:
                entries = supplier_entries(text)
            except ValueError as reason:
                problems.append(f"supplier list that cannot be checked: {path}, {where} ({reason})")
                continue
            if entries:
                problems.append(
                    f"filled supplier list: {path}, {where} ({plural(entries, 'entry', 'entries')})"
                )
    return checked


def check_lists_under_other_names(root, tracked, problems):
    """Look for a filled list that hides under another name.

    Every other tracked Python file that names SUPPLIERS is read (from the index) and fails
    when it sets a SUPPLIERS dictionary with entries at the top level. Code that only builds
    SUPPLIERS (for example from a file at run time) passes. Any other tracked file whose name
    starts with 'suppliers' fails. Returns (Python files read, files named like a list).
    """
    named = [path for path in tracked if named_like_supplier_list(path)]
    for path in named:
        problems.append(f"file named like a supplier list: {path}")
    python = [path for path in python_files_naming(root, "SUPPLIERS") if not is_supplier_list(path)]
    for path in python:
        text = index_text(root, path)
        if text is None:
            continue
        try:
            tree = parse(text)
        except SyntaxError:
            continue  # ruff reports broken Python; a file Python cannot read holds no dictionary
        for node in tree.body:
            entries = written_entries(node.value) if sets_suppliers(node) else None
            if entries:
                problems.append(
                    f"SUPPLIERS dictionary with entries in another file: {path} "
                    f"({plural(entries, 'entry', 'entries')})"
                )
                break
    return len(python), len(named)


def check_data_files(tracked, problems):
    """Check tracked files by extension. Returns (data files found, allowed ones)."""
    found = allowed = 0
    for path in tracked:
        if not is_data_file(path):
            continue
        found += 1
        if path in ALLOWED_DATA_FILES:
            allowed += 1
        else:
            problems.append(f"data file or archive that is not on the allow-list: {path}")
    return found, allowed


def check_notebooks(root, tracked, problems):
    """Check tracked notebooks for outputs, execution counts and attachments."""
    notebooks = [path for path in tracked if PurePosixPath(path).suffix.lower() == ".ipynb"]
    for path in notebooks:
        text = index_text(root, path)
        if text is None and (root / path).is_file():
            text = (root / path).read_text(encoding="utf-8", errors="replace")
        if text is None:
            problems.append(f"notebook that cannot be read: {path}")
            continue
        try:
            outputs, counts, attachments = notebook_counts(text)
        except ValueError as reason:
            problems.append(f"notebook that cannot be checked: {path} ({reason})")
            continue
        if outputs or counts or attachments:
            problems.append(
                f"notebook with outputs: {path} ({plural(outputs, 'code cell')} with outputs, "
                f"{counts} with an execution count, {plural(attachments, 'cell')} with attachments)"
            )
    return len(notebooks)


def check(root):
    """Run all checks on the repository at root. Returns (summary lines, problem lines)."""
    tracked = tracked_files(root)
    problems = []
    found, allowed = check_data_files(tracked, problems)
    before = len(problems)
    notebooks = check_notebooks(root, tracked, problems)
    bad_notebooks = len(problems) - before
    before = len(problems)
    lists = check_supplier_lists(root, set(tracked), problems)
    bad_lists = len(problems) - before
    before = len(problems)
    python, named = check_lists_under_other_names(root, tracked, problems)
    bad_other = len(problems) - before
    stale = sorted(path for path in ALLOWED_DATA_FILES if path not in tracked)
    summary = [
        f"Client-data check on {plural(len(tracked), 'tracked file')}",
        f"- data files and archives by extension: {found} tracked, {allowed} on the allow-list, "
        f"{found - allowed} blocked",
        f"- notebooks: {notebooks} tracked, {bad_notebooks} blocked",
        f"- supplier lists: {plural(lists, 'copy', 'copies')} checked, {bad_lists} blocked",
        f"- lists under other names: {plural(python, 'Python file')} that name SUPPLIERS, "
        f"{plural(named, 'file')} named like a supplier list, {bad_other} blocked",
    ]
    summary += [f"- note: allow-list entry no longer tracked: {path}" for path in stale]
    return summary, problems


HOW_TO_FIX = """How to fix it:
- Data file or archive: take it out of git and keep your own copy with:
  git rm --cached "<path>". Only our own or made-up files may stay; add them to
  ALLOWED_DATA_FILES in tools/check_client_data.py, with the reason, in the same pull request.
- Notebook: clear all outputs (VS Code: "Clear All Outputs"), save it and stage it again.
- Supplier list: in the repository the file must stay empty (SUPPLIERS = {}).
  "git restore <path>" puts the empty file back. Keep a filled list only outside git.
- A list under another name: take the file out of git (git rm --cached "<path>"). Only the
  empty src/ceva_helper/lists/suppliers.py may have a name that starts with "suppliers".
The rules are in docs/decisions/0004-client-data-rules.md."""


def main(argv=None):
    """Run the check and print counts and paths only. Returns the exit code."""
    parser = argparse.ArgumentParser(
        description="Fail when a tracked file looks like client data. Prints counts and paths only."
    )
    parser.add_argument(
        "--root",
        type=Path,
        default=Path.cwd(),
        help="a folder inside the repository to check (default: the current folder)",
    )
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        # file names can hold characters a Windows console cannot show
        sys.stdout.reconfigure(errors="backslashreplace")
    try:
        root = repo_root(args.root)
        summary, problems = check(root)
    except CheckError as error:
        print(f"The client-data check could not run: {error}.")
        return 2
    print("\n".join(summary))
    if not problems:
        print("OK: no client data found.")
        return 0
    for problem in problems:
        print(f"BLOCKED {problem}")
    print(f"FAILED: {plural(len(problems), 'problem')}. Nothing from inside the files was printed.")
    print(HOW_TO_FIX)
    return 1


if __name__ == "__main__":
    sys.exit(main())

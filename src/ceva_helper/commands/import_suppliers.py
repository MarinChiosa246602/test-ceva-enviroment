"""Turn CEVA's supplier list file (xlsx or csv) into lists/suppliers.py, a Python dictionary.

Run it in the code folder (the one with pyproject.toml), in PowerShell:

    uv run ceva-import-suppliers "<path to the supplier xlsx or csv>"

It reads the file read-only and finds the columns the same way the helper does
(supplier_names.read_supplier_file: one header holding 'number' or ending with 'id', one holding
'name'). It writes src/ceva_helper/lists/suppliers.py (or the file given with --out), sorted by
supplier number, and prints only counts, never a name. Run it again after every new supplier
list: it writes the whole file again. Start the helper again afterwards, so it reads the new list.

The file it writes is CEVA data. Keep it on CEVA's laptops, never in a public place.
"""

import argparse
import ast
import re
import sys
from datetime import date
from pathlib import Path

from ceva_helper.core.settings import SUPPLIERS_PY
from ceva_helper.lists.supplier_names import read_supplier_file

OUT = SUPPLIERS_PY  # src/ceva_helper/lists/suppliers.py
# The docstring of lists/suppliers.py. The file in the package has the same one (a test checks).
DOCSTRING = """CEVA's supplier list: supplier number -> the supplier name as TOPdesk uses it.

The helper reads a supplier number from the email (the Seller ID line for LVB, with '-r'
added, or the Leverancier line for Own). TOPdesk stores the supplier as a name, so the helper
looks the number up here and shows the name an agent would pick.

This file is made by a command, from CEVA's supplier list file (xlsx or csv). In PowerShell, in
the code folder:

    uv run ceva-import-suppliers "<path to the supplier xlsx or csv>"

Run it again after every new supplier list: it writes this whole file again, so changes made
by hand are lost. While SUPPLIERS is empty, the helper reads the supplier list file instead
(see src/ceva_helper/lists/supplier_names.py).

This list is CEVA data. Keep it on CEVA's laptops and never put it in a public place, such as
a public code repository or a shared folder outside CEVA.
"""


class RefusedError(Exception):
    """The list cannot be turned into a dictionary; the message says why (never a name)."""


def number_order(number):
    """Sort by the number in the text (100042 before 1000420), then by the text itself.

    Capitals do not count, and the sort keeps the file's order for '100042-r' and '100042-R',
    so the helper finds the same first name as in the file.
    """
    digits = re.search(r"\d+", number)
    return (int(digits.group(0)) if digits else float("inf"), number.lower())


def read_list(path):
    """Read the supplier list file. Returns ({supplier number: name} sorted by number, twice).

    Both texts are kept exactly as in the list. A number text that comes twice keeps its first
    name, as the helper does when it reads the file. Spellings that differ (like '100042-r' and
    '100042-R') stay apart, so the helper sees the same two names as in the file and does not
    guess between them for the digits alone. twice = how many numbers come more than once with
    different names.
    """
    if not str(path or "").strip():
        raise RefusedError("no supplier list file was named")
    names, note = read_supplier_file(path)  # only this file, never another place
    if names is None:
        raise RefusedError(note.split(";")[0])  # the reason, without "Supplier stays a number"
    table, seen = {}, {}
    for number, name in zip(names.frame["supplier_id"], names.frame["supplier_name"], strict=True):
        if number and name:
            table.setdefault(number, name)
            seen.setdefault(number.lower(), set()).add(name)
    if not table:
        raise RefusedError(f"{Path(path).name} holds 0 suppliers with both a number and a name")
    twice = sum(1 for found in seen.values() if len(found) > 1)
    return {number: table[number] for number in sorted(table, key=number_order)}, twice


def render(table, made_on=None):
    """The text of lists/suppliers.py for this table. made_on=None gives the empty package file."""
    if made_on is None:
        head = ["# Empty in this package: fill it with uv run ceva-import-suppliers (see below)."]
    else:
        head = [
            f"# Made on {made_on} by uv run ceva-import-suppliers: {len(table)} suppliers.",
            "# Changes made by hand are lost when the command runs again.",
        ]
    lines = [*head, f'"""{DOCSTRING}"""', ""]
    if table:
        # repr() writes every text so that quotes and backslashes in a name stay as they are.
        # 'fmt: off' keeps the code formatter from changing those texts.
        lines += ["# fmt: off", "SUPPLIERS = {"]
        lines += [f"    {number!r}: {name!r}," for number, name in table.items()]
        lines += ["}", "# fmt: on"]
    else:
        lines.append("SUPPLIERS = {}")
    return "\n".join(lines) + "\n"


def reads_back(text):
    """The SUPPLIERS dictionary in a rendered text, read back without running it."""
    for node in ast.parse(text).body:
        if isinstance(node, ast.Assign) and [t.id for t in node.targets] == ["SUPPLIERS"]:
            return ast.literal_eval(node.value)
    return None


def write(table, out):
    """Write the file for this table, through a temporary file, and check it reads back the same."""
    text = render(table, date.today().isoformat())
    if reads_back(text) != table:
        raise RefusedError("the dictionary would not read back the same")
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(out.name + ".tmp")
    try:
        tmp.write_text(text, encoding="utf-8", newline="\n")
        tmp.replace(out)
    finally:
        tmp.unlink(missing_ok=True)  # never leave a copy of the list behind


def main(argv=None):
    """Read the list, write the dictionary, print the count. Returns the exit code."""
    ap = argparse.ArgumentParser(prog="ceva-import-suppliers", description=__doc__.splitlines()[0])
    ap.add_argument("supplier_file", help="CEVA's supplier list, xlsx or csv")
    ap.add_argument(
        "--out",
        default=str(OUT),
        help="the file to write (default src/ceva_helper/lists/suppliers.py)",
    )
    a = ap.parse_args(argv)
    if a.out == str(OUT) and "site-packages" in Path(OUT).parts:
        # an installed copy, not the code folder: the next install would replace the list
        print(
            "Stopped: this helper is an installed copy (in site-packages), so the next install "
            "would remove the list. Run it in the code folder after uv sync, or name the file "
            "with --out. Nothing was written.",
            file=sys.stderr,
        )
        return 1
    try:
        table, twice = read_list(a.supplier_file)
        write(table, a.out)
    except RefusedError as stop:
        print(f"Stopped: {stop}. Nothing was written.", file=sys.stderr)
        return 1
    except OSError as error:  # the file could not be written (a folder that is read-only, say)
        print(
            f"Stopped: {Path(a.out).name} could not be written ({type(error).__name__}). "
            "Nothing was written.",
            file=sys.stderr,
        )
        return 1
    print(f"Done: {len(table)} suppliers written to {Path(a.out).name}.")
    if twice:
        print(
            f"Note: {twice} supplier number(s) come twice with different names. Check them in "
            "your list: the helper uses the first of the names."
        )
    print("Start the helper again, so it reads the new list.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

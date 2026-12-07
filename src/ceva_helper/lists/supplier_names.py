"""CEVA's supplier list: supplier number -> the supplier name as TOPdesk uses it.

The helper reads a supplier NUMBER from the email (the Seller ID line for LVB, with '-r'
added, or the Leverancier line for Own). TOPdesk stores the supplier as a NAME: for partners
(LVB) the number and a name together, for suppliers (Own) the name only. CEVA's list (the
'Suppliers V2.xlsx' file from CEVA, anonymised names) links the two, so the helper can show
and compare the name an agent would really pick.

The list is CEVA data: it stays on CEVA's laptops (never in a public place), a file is opened
read-only, and nothing from it is written anywhere (only ceva-import-suppliers writes
src/ceva_helper/lists/suppliers.py, when you ask it to).

Where the list is looked for, in this order:
  1. a file you name: --supplier-file (ceva-topdesk-test) or the environment variable
     CEVA_SUPPLIER_FILE (a full path, xlsx or csv);
  2. otherwise the SUPPLIERS dictionary in src/ceva_helper/lists/suppliers.py, when it is
     not empty (made from the file with uv run ceva-import-suppliers);
  3. otherwise <CEVA_DATA_DIR>/03 Reference/Suppliers V2.xlsx, when it is there;
  4. otherwise there is no list, and the Supplier stays a number.
"""

import importlib
import os
import re
from pathlib import Path

import pandas as pd

from ceva_helper.core.settings import DATA_DIR

DEFAULT_FILE = DATA_DIR / "03 Reference" / "Suppliers V2.xlsx"
DIGITS = re.compile(r"\d{3,8}")


def supplier_dict():
    """The SUPPLIERS dictionary of lists/suppliers.py. Returns (dict, problem note or "").

    Imported only here, so a broken suppliers.py never stops the helper (or the converter that
    makes a new one): the list is then simply not used, and the note says why.
    """
    try:
        # lists/suppliers.py, next to this file; import_module looks in sys.modules first, so a
        # test can make this import fail
        suppliers = importlib.import_module("ceva_helper.lists.suppliers")
    except Exception as error:  # the message could hold list content: name the type only
        return {}, f"src/ceva_helper/lists/suppliers.py could not be read ({type(error).__name__})"
    table = getattr(suppliers, "SUPPLIERS", None)
    if not isinstance(table, dict):
        return {}, "src/ceva_helper/lists/suppliers.py has no SUPPLIERS dictionary"
    return table, ""


def _clean(value):
    """A cell as text: no spaces at the ends, no '.0' that Excel adds to whole numbers."""
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return ""
    text = str(value).strip()
    return text[:-2] if re.fullmatch(r"\d+\.0", text) else text


class SupplierNames:
    """Look up the TOPdesk supplier name for a supplier number from an email."""

    def __init__(self, frame):
        """frame: a DataFrame with the columns supplier_id and supplier_name (text)."""
        self.frame = frame
        self.by_id = {}
        by_digits = {}
        for number, name in zip(frame["supplier_id"], frame["supplier_name"], strict=True):
            if not number or not name:
                continue
            self.by_id.setdefault(number.lower(), name)
            match = DIGITS.search(number)
            if match:
                by_digits.setdefault(match.group(0), set()).add(name)
        # a number without '-r' (or with) still finds its name, but only when it is not
        # ambiguous: two different names for the same digits are not guessed
        self.by_digits = {d: next(iter(n)) for d, n in by_digits.items() if len(n) == 1}

    def as_frame(self):
        """The list for pipeline.check_supplier(): every number spelling that finds one name."""
        rows = dict(self.by_id)
        for digits, name in self.by_digits.items():
            rows.setdefault(digits, name)
            rows.setdefault(digits + "-r", name)
        return pd.DataFrame({"supplier_id": list(rows), "supplier_name": list(rows.values())})

    def __len__(self):
        """Number of rows with both a number and a name."""
        return len(self.by_id)

    def name_for(self, number):
        """The TOPdesk name for a number like '100042-r' or '100042'; None when not found."""
        number = _clean(number).lower()
        if not number:
            return None
        if number in self.by_id:
            return self.by_id[number]
        match = DIGITS.search(number)
        return self.by_digits.get(match.group(0)) if match else None


def load_supplier_names(path=None):
    """CEVA's supplier list, from the first place that has it. Returns (SupplierNames or None, a note).

    The order (see the top of this file): a file you name (path, or CEVA_SUPPLIER_FILE), then
    the SUPPLIERS dictionary of lists/suppliers.py when it is not empty, then the default file
    in the data folder. The note says where the list came from, or why there is none.
    """
    env = (os.environ.get("CEVA_SUPPLIER_FILE") or "").strip()
    if path or env:  # a file you named: only that file, never another place
        return read_supplier_file(Path(path or env))
    table, problem = supplier_dict()
    if table:
        frame = pd.DataFrame(
            {
                "supplier_id": [_clean(k) for k in table],
                "supplier_name": [_clean(v) for v in table.values()],
            }
        )
        names = SupplierNames(frame)
        return names, (
            f"CEVA's supplier list from src/ceva_helper/lists/suppliers.py: {len(names)} suppliers"
        )
    if DEFAULT_FILE.exists():
        names, note = read_supplier_file(DEFAULT_FILE)
        return names, f"{note} ({problem})" if problem else note
    why = problem or "src/ceva_helper/lists/suppliers.py is empty"
    return None, (
        f"CEVA's supplier list was not found ({why}, and {DEFAULT_FILE.name} is not in the "
        "data folder); Supplier stays a number"
    )


def read_csv(path):
    """A csv as text columns: commas or semicolons (found from the header), UTF-8 or cp1252."""
    try:
        return pd.read_csv(path, dtype=str, sep=None, engine="python", encoding="utf-8-sig")
    except UnicodeDecodeError:  # saved by Excel with Windows letters
        return pd.read_csv(path, dtype=str, sep=None, engine="python", encoding="cp1252")


def read_supplier_file(path):
    """Read one supplier list file (xlsx or csv) read-only. Returns (SupplierNames or None, a note).

    The columns are found by their header: one holding 'number' (or ending with 'id'), one
    holding 'name'. A csv may be separated by commas or semicolons, in UTF-8 or the Windows
    letters of Excel (cp1252). Returns None (and the reason) when the file is missing or its
    columns are not found.
    """
    path = Path(path)
    if not path.exists():
        return None, f"CEVA's supplier list was not found ({path.name}); Supplier stays a number"
    try:
        if path.suffix.lower() in (".xlsx", ".xlsm", ".xls"):
            raw = pd.read_excel(path, dtype=str)
        else:
            raw = read_csv(path)
    except Exception as error:  # the message could hold file content: name the type only
        return None, f"CEVA's supplier list could not be read ({type(error).__name__})"
    heads = {str(c).strip().lower(): c for c in raw.columns}
    num_col = next((c for h, c in heads.items() if "number" in h or h.endswith("id")), None)
    name_col = next((c for h, c in heads.items() if "name" in h), None)
    if num_col is None or name_col is None or num_col == name_col:
        return None, (
            "CEVA's supplier list has no columns for the number and the name (one header must "
            "hold 'number' or end with 'id', another must hold 'name')"
        )
    frame = pd.DataFrame(
        {
            "supplier_id": [_clean(v) for v in raw[num_col]],
            "supplier_name": [_clean(v) for v in raw[name_col]],
        }
    )
    names = SupplierNames(frame)
    return names, f"CEVA's supplier list read (read-only) from {path.name}: {len(names)} suppliers"

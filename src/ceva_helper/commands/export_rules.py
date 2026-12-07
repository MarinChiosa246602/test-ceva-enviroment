"""Export the learned rules to one small file, so the helper can run WITHOUT the data folder.

Run it once, on the laptop that holds the data folder (folder 10 with helper_store.sqlite):

    uv run ceva-export-rules

It writes src/ceva_helper/core/rules/learned_rules.json with only the three lookup tables the
rules use:
  - Type verzoek value -> Category
  - Type verzoek value -> Subcategory
  - site (Locatie, normalised) -> Operator Group
plus three settings (the zero code token and the learning dates). The keys are the Type texts
and site spellings as senders typed them. No ticket text, no ticket numbers, no names of
people, no counts. Check the file once before you share it.

The helper store is opened read-only. Nothing else is read or written.
"""

import argparse
import json
import re
import sqlite3
import sys
from datetime import date
from pathlib import Path

from ceva_helper.core.settings import RULES_FILE, SIM_DIR

OUT = RULES_FILE  # src/ceva_helper/core/rules/learned_rules.json
LONG_NUMBER = re.compile(r"\d{6,}")  # a seller, supplier or product number: never a rule


def read_rules(store):
    """The three lookup tables (key -> value) and the settings, from the store, read-only."""
    db = sqlite3.connect(Path(store).as_uri() + "?mode=ro", uri=True)
    try:
        tables = {}
        for name in ("category", "subcategory", "site"):
            cur = db.execute(f"SELECT * FROM lookup_{name}")  # noqa: S608  (fixed names)
            cols = [c[0] for c in cur.description]
            value = cols.index("value")
            rows = {str(row[0]): str(row[value]) for row in cur.fetchall()}
            # a rule whose key or label holds a long number is noise (for example a seller
            # number typed in the Locatie line); it is left out so no such number is shared
            tables[name] = {
                k: v
                for k, v in rows.items()
                if not (LONG_NUMBER.search(k) or LONG_NUMBER.search(v))
            }
            tables[f"{name} left out"] = len(rows) - len(tables[name])
        cur = db.execute("SELECT * FROM settings")
        row = dict(zip([c[0] for c in cur.description], cur.fetchone(), strict=True))
    finally:
        db.close()
    settings = {k: row.get(k) for k in ("zero_code", "train_end", "test_start")}
    return tables, settings


def main(argv=None):
    """Read the store, write the rules file, print counts only."""
    ap = argparse.ArgumentParser(prog="ceva-export-rules", description=__doc__.splitlines()[0])
    ap.add_argument("--store", default=str(SIM_DIR / "helper_store.sqlite"), help="helper store")
    ap.add_argument("--out", default=str(OUT), help="where to write the rules file")
    a = ap.parse_args(argv)
    store = Path(a.store)
    if not store.exists():
        print(f"The helper store was not found: {store}. Set CEVA_DATA_DIR first.")
        return 4
    tables, settings = read_rules(store)
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    data = {
        "what": (
            "Learned rules of the CEVA ticket helper: Type text and site spellings to labels, plus "
            "the zero code of the anonymised export. No ticket text, no person, seller or supplier."
        ),
        "made_on": date.today().isoformat(),
        "category": tables["category"],
        "subcategory": tables["subcategory"],
        "site": tables["site"],
        "settings": settings,
    }
    # one newline at the end, so the file passes the end-of-file check of the pre-commit hooks
    text = json.dumps(data, indent=1, ensure_ascii=True, sort_keys=True) + "\n"
    out.write_text(text, encoding="utf-8", newline="\n")
    print(
        f"Rules written to {out}: Category {len(tables['category'])}, "
        f"Subcategory {len(tables['subcategory'])}, Operator Group {len(tables['site'])} rows."
    )
    left = sum(tables[f"{n} left out"] for n in ("category", "subcategory", "site"))
    print(f"Rules left out because they hold a long number: {left}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

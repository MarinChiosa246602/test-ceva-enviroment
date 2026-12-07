"""CEVA's warehouse list: the Operator Group the helper proposes for the Locatie line of an email.

CEVA sent us this table (compound name, city, site name). The compound name is the Operator
Group in TOPdesk. The helper looks the Locatie line up in this table first. Only when the
spelling is not here, it uses the spellings learned from earlier tickets (the helper store, or
src/ceva_helper/core/rules/learned_rules.json), for example XL or VW.

How a spelling is matched. Capitals, spaces, hyphens and other signs do not count, so
"BFC XL", "bfc-xl" and "BFCXL" are the same spelling.
  - Every compound name finds itself.
  - A site name or a city finds its compound only when it belongs to one compound only.
    Four warehouses are in Waalwijk, so "Waalwijk" alone finds nothing.
  - A compound name always wins over the site name or the city of another row. The site name
    "BFC" belongs to two rows, but "BFC" is also a compound name, so it finds "BFC".

CEVA can add or change rows: one row per line, in the same shape as the rows below, anywhere
between the two curly brackets of WAREHOUSES. Then, in the code folder:

    uv run pytest -q tests/test_suppliers_dict_and_warehouses.py
    uv run ceva-warehouse "<a Locatie text>"

The second command prints the Operator Group the list gives for that text. Start the helper
again after a change. This file is code: a change also changes the 'code files' line of
uv run ceva-check-setup.
"""

import argparse
import re
import sys

WAREHOUSES = {
    # compound name (= Operator Group in TOPdesk): (city, site name)
    "BFC": ("Waalwijk", "BFC"),
    "BFC 2": ("Waalwijk", "BFC"),
    "BFC XL": ("Nieuwegein", "BFC XL"),
    "BFC XL2": ("Oosterhout", "BFC XL2"),
    "BRC": ("Waalwijk", "BRC"),
    "TEST group": ("Teststad", "TEST Warehouse Alpha"),  # only in CEVA's TOPdesk test environment
    "Veerweg": ("Waalwijk", "Veerweg"),
}


def spelling_key(value):
    """A spelling as the helper compares it: capitals, letters and digits only.

    The same rule as pipeline.norm_location() (a test checks that both agree).
    """
    return re.sub(r"[^A-Z0-9]", "", (value or "").upper())


def spellings(table=None):
    """Turn the table into spelling -> compound name. A city or site name of two compounds is left out.

    table: a dict like WAREHOUSES (the default). A row in a wrong shape, or two compound names
    with one spelling (like "X 1" and "X-1"), stop with a ValueError that names the row.
    """
    table = WAREHOUSES if table is None else table
    compounds, others = {}, {}
    for compound, row in table.items():
        if not isinstance(row, tuple | list) or len(row) != 2:
            raise ValueError(
                f"warehouses.py: the row of '{compound}' must be (city, site name), "
                "two texts in brackets"
            )
        key = spelling_key(compound)
        if key in compounds:
            raise ValueError(
                f"warehouses.py: '{compound}' and '{compounds[key]}' are the same spelling "
                "(capitals, spaces and signs do not count); keep one of the two rows"
            )
        compounds[key] = compound
        for text in row:  # the city and the site name
            others.setdefault(spelling_key(text), set()).add(compound)
    out = {}
    for key, found in others.items():
        if key and key not in compounds and len(found) == 1:
            out[key] = next(iter(found))
    for key, compound in compounds.items():
        if key:  # a compound name always wins
            out[key] = compound
    return out


def main(argv=None):
    """Print the Operator Group the warehouse list gives for each Locatie text (ceva-warehouse)."""
    ap = argparse.ArgumentParser(
        prog="ceva-warehouse",
        description="Print the Operator Group that CEVA's warehouse list gives for a Locatie text.",
    )
    ap.add_argument("texts", nargs="*", metavar="text", help='a Locatie text, like "BFC XL"')
    # every word is a Locatie text, also one that starts with a dash; only a first -h or
    # --help asks for the help
    texts = sys.argv[1:] if argv is None else list(argv)
    if texts[:1] in (["-h"], ["--help"]):
        ap.parse_args(texts)  # prints the help and stops with exit code 0
    if not texts:
        print('Give a Locatie text, like: uv run ceva-warehouse "BFC XL"')
        return 4
    found = spellings()
    for text in texts:
        compound = found.get(spelling_key(text))
        if compound:
            print(f'Locatie "{text}" -> Operator Group {compound} (CEVA warehouse list)')
        else:
            print(
                f'Locatie "{text}" -> not in the warehouse list '
                "(the helper then tries the spellings learned from earlier tickets)"
            )
    return 0


if __name__ == "__main__":
    sys.exit(main())

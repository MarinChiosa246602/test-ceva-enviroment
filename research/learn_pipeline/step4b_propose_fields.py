"""Try step 4b (propose_fields) and step 4c (check_supplier) on MADE-UP emails. No CEVA data is used.

The real lookup tables are learned from old tickets by ceva-build (src/ceva_helper/commands/build.py, step 4 of the journey).
Here we use small MADE-UP lookup tables with the same shape, so you can see how the code uses them.

Run from the top folder of the repository:  uv run python research/learn_pipeline/step4b_propose_fields.py
"""

import pandas as pd

from ceva_helper.core.pipeline import (
    check_supplier,
    classify,
    clean_email,
    norm_location,
    propose_fields,
    read_form,
)

# MADE-UP lookup tables (same shape as the real ones: email value -> most common TOPdesk value)
LOOKUPS = {
    "category": {"hermetingsverzoek": "Category X", "voorraadcontrole": "Category Y"},
    "subcategory": {"hermetingsverzoek": "Subcategory X1", "voorraadcontrole": "Subcategory Y1"},
    "site": {"BFC2": "Queue BFC2", "BFCXL": "Queue BFC XL"},
}
# MADE-UP supplier list (the demo one has real IDs with made-up names; here both are made up)
SUPPLIERS = pd.DataFrame(
    {"supplier_id": ["1234567-r", "54321"], "supplier_name": ["Demo Seller A", "Demo Supplier B"]}
)

EMAILS = {
    "1 LVB, all known": "10-10-2026 09:15 PERSON_000:\nOnderwerp: Partnervraag\n"
    "Type verzoek: Hermetingsverzoek\nLocatie: BFC2\nSeller ID: 1234567\nITEM000000111 2x",
    "2 Own, site spelled 'bfc-xl'": "10-10-2026 09:20 PERSON_000:\nOnderwerp: Input DC\n"
    "Type verzoek: Voorraadcontrole\nLocatie: bfc-xl\nLeverancier: 54321 (ACME)\nITEM000000222",
    "3 LVB, unknown type and site": "10-10-2026 09:25 PERSON_000:\nOnderwerp: Partnervraag\n"
    "Type verzoek: Surplus\nLocatie: BFC9\nSeller ID: 7654321\nITEM000000333",
}

print(
    "norm_location examples:",
    {s: norm_location(s) for s in ["BFC XL", "bfc-xl", "BFCXL", " BFC 2 "]},
)
for name, email in EMAILS.items():
    parts = clean_email(email)
    form = read_form(parts["body"])
    kind = classify(parts, form)
    props = propose_fields(form, kind, LOOKUPS)
    print(f"\n{name}")
    for field, (value, rule, evidence) in props.items():
        print(f"  {field:15s} = {value!r:18s} because {rule!r:42s} line: {evidence!r}")
    print("  supplier check:", check_supplier(form, props, SUPPLIERS))

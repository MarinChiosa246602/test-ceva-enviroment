"""Try step 5 (template_check), step 6 (history_for) and run() (all steps at once) on MADE-UP data. No CEVA data.

The real product history is built from old tickets by ceva-build (src/ceva_helper/commands/build.py, step 4 of the journey).
Here we use a small MADE-UP history with the same columns, and made-up ticket numbers (DEMO-...).

Run from the top folder of the repository:  uv run python research/learn_pipeline/step5_6_template_history_run.py
"""

import pandas as pd

from ceva_helper.core.pipeline import (
    classify,
    clean_email,
    history_for,
    product_codes,
    read_form,
    run,
    template_check,
)

# ---------------------------------------------------------------- step 5: template check on 3 made-up emails
EMAILS = {
    "A LVB Hermeting, complete": "10-10-2026 09:15 PERSON_000:\nOnderwerp: Partnervraag\n"
    "Type verzoek: Hermetingsverzoek\nLocatie: BFC2\nSeller ID: 1234567\nITEM000000111 2x",
    "B LVB Hermeting, no product": "10-10-2026 09:15 PERSON_000:\nOnderwerp: Partnervraag\n"
    "Type verzoek: Hermetingsverzoek\nLocatie: BFC2\nSeller ID: 1234567",
    "C Own Voorraadcontrole, no problem text": "10-10-2026 09:20 PERSON_000:\nOnderwerp: Input DC\n"
    "Type verzoek: Voorraadcontrole\nLocatie: BFC1\nOwner: BOL\nITEM000000222",
}
print("STEP 5: template check")
for name, email in EMAILS.items():
    parts = clean_email(email)
    form = read_form(parts["body"])
    codes = product_codes(parts["body"])
    result = template_check(classify(parts, form), form, codes)
    missing = [c["field"] for c in result["checks"] if not c["present"]]
    print(
        f"  {name:40s} template={result['template']!r:26s} complete={result['complete']}  missing={missing}"
    )

# ---------------------------------------------------------------- step 6: history on a made-up product history
T = pd.Timestamp
history = pd.DataFrame(
    {
        "Call Number": ["DEMO-A", "DEMO-B", "DEMO-C", "DEMO-D", "DEMO-E", "DEMO-NOW"],
        "code": ["ITEM000000111"] * 6,
        "created": [
            T("2026-09-01"),
            T("2026-10-05"),
            T("2026-10-08"),
            T("2026-06-01"),
            T("2026-10-11"),
            T("2026-10-10 09:15"),
        ],
        "completed": [T("2026-09-03"), T("2026-10-07"), pd.NaT, T("2026-06-02"), pd.NaT, pd.NaT],
        "Closure Code": ["Code 1", "Code 2", None, "Code 3", None, None],
    }
)
# the same shape the app uses: code -> its rows (iter() is needed: dict() on a GroupBy fails)
lines = dict(iter(history.groupby("code")))
print("\nSTEP 6: the made-up history of ITEM000000111")
print(history.to_string(index=False))
print("\nhistory_for() for the new email (DEMO-NOW, arrived 10 Oct 2026 09:15):")
for row in history_for(
    ["ITEM000000111", "ITEM000000999"], "DEMO-NOW", T("2026-10-10 09:15"), lines
):
    print(" ", row)

# ---------------------------------------------------------------- run(): all steps at once
LOOKUPS = {
    "category": {"hermetingsverzoek": "Category X"},
    "subcategory": {"hermetingsverzoek": "Subcategory X1"},
    "site": {"BFC2": "Queue BFC2"},
}
ticket = pd.Series(
    {
        "Call Number": "DEMO-NOW",
        "request": EMAILS["A LVB Hermeting, complete"],
        "created": T("2026-10-10 09:15"),
    }
)
result = run(ticket, LOOKUPS, lines, zero_code=None)
print("\nrun() gives back one package with these parts:")
for key, value in result.items():
    print(f"  {key:10s} = {value}")

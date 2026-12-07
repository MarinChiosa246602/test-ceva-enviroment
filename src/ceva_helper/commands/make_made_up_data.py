"""Make MADE-UP data in the same shape as CEVA's export, so you can try the whole helper without real data.

Nothing in it is real. Every ticket, email, name, number and label is invented by this command.
The labels (Category, Subcategory, Operator Group, closure codes) are plain English made-up names,
so nobody mixes them up with the real TOPdesk values.

It writes one folder (default: made_up_data in the code folder, next to src/) with the same file names
the build (ceva-build) looks for:

    01 Tickets/2026-10-05 Logged tickets 2025-2026 (with Site).xlsx              the ticket list
    02 Request and Action text/2026-10-03 Requests-actions 2025-2026 (anonymized, UTF-8).csv
                                                                                the email and the trail
    03 Reference/Suppliers V2.xlsx                                              a made-up supplier list
    11 First message to colleague/first_message_to_colleague.parquet            examples for the draft

Then you run the normal steps on it, in a plain PowerShell window:

    uv run ceva-made-up-data
    $env:CEVA_DATA_DIR = "<the folder it prints>"
    uv run ceva-build
    uv run ceva-train
    uv run ceva-app

The emails look like CEVA's anonymised export: people are PERSON_ and OPERATOR_ tokens and
products are ITEM tokens. The same seed always gives the same files; only the save time that
the two xlsx files hold is new on every run.
"""

import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from ceva_helper.core.pipeline import clean_email
from ceva_helper.core.settings import MADE_UP_DIR  # made_up_data in the code folder
from ceva_helper.draft import mask  # the same masking the draft uses

FIRST_DAY = pd.Timestamp("2025-02-04")  # CEVA switched to the current closure codes on this day
LAST_DAY = pd.Timestamp("2026-09-30")
TEST_START = pd.Timestamp("2026-07-01")  # the build learns before this day and tests from it
ZERO_CODE = (
    "ITEM000000249"  # in CEVA's export the number 0 is one ITEM token (the zero code); we copy that
)

# One entry per request type: the Type line, the made-up labels, how often it comes,
# what the sender writes (Dutch and English) and what the agent asks the warehouse colleague.
REQUESTS = [
    {
        "type": ["Voorraadcontrole", "voorraadcheck"],
        "category": "Stock",
        "sub": "Stock check",
        "share": 0.24,
        "codes": ["Stock corrected", "No difference found"],
        "nl": [
            "Partner ziet een verschil tussen de voorraad in het systeem en de fysieke voorraad.",
            "Graag een telling van de onderstaande producten.",
            "Volgens de partner klopt de voorraad niet, kunnen jullie dit controleren?",
            "Er staat minder op de locatie dan in het systeem, graag nakijken.",
        ],
        "en": [
            "The partner sees a difference between the stock in the system and the shelf.",
            "Please count the products below, the numbers do not match.",
        ],
        "ask": [
            "Could you please count the products below and tell me the quantity you find?",
            "Can you check the shelf for these products and let me know the count?",
        ],
    },
    {
        "type": ["Hermeting", "hermetingsverzoek"],
        "category": "Measurement",
        "sub": "Re-measure",
        "lvb_only": True,  # the Own guideline has no template for this type
        "share": 0.22,
        "codes": ["Measured again, data updated", "Measurement was right"],
        "nl": [
            "De afmetingen in het systeem kloppen niet, graag opnieuw meten.",
            "Het product lijkt groter dan opgegeven, kunnen jullie het hermeten?",
            "Graag gewicht en afmetingen van deze artikelen controleren.",
            "Partner krijgt te hoge kosten door verkeerde afmetingen, graag hermeten.",
        ],
        "en": [
            "The size in the system looks wrong, please measure the products again.",
            "Could the weight and size of these items be checked?",
        ],
        "ask": [
            "Could you please measure the products below again and send me the size and weight?",
            "Can you measure these products once more? The partner thinks the size is wrong.",
        ],
    },
    {
        "type": ["Missende items", "missende items/zending"],
        "category": "Inbound",
        "sub": "Missing items",
        "share": 0.16,
        "codes": ["Items found", "Items not found"],
        "nl": [
            "Er missen items uit de zending van vorige week.",
            "Niet alle producten van de packlist zijn ontvangen.",
            "Partner heeft meer verstuurd dan er is ingeboekt.",
        ],
        "en": [
            "Some items of the delivery were not booked in.",
            "Not all products on the packlist arrived.",
        ],
        "ask": [
            "Could you please check if the items below came in with the delivery and where they are?",
            "Can you look for these items? They are on the packlist but were not booked in.",
        ],
    },
    {
        "type": ["Surplus"],
        "category": "Inbound",
        "sub": "Surplus",
        "lvb_only": True,  # the Own guideline has no template for this type
        "share": 0.07,
        "codes": ["Surplus booked", "No surplus found"],
        "nl": [
            "Er zijn meer producten ontvangen dan aangemeld.",
            "Er ligt een overschot van deze artikelen, graag inboeken.",
        ],
        "en": ["We received more products than were announced."],
        "ask": ["Could you please check the extra items of this delivery and confirm the count?"],
    },
    {
        "type": ["Omstickerverzoek"],
        "category": "Value added services",
        "sub": "Re-sticker",
        "lvb_only": True,  # the Own guideline has no template for this type
        "share": 0.07,
        "codes": ["Labels replaced"],
        "nl": [
            "Graag deze producten omstickeren, het label is verkeerd.",
            "Het verkeerde etiket zit op de artikelen, kunnen jullie dit aanpassen?",
        ],
        "en": ["Please put new labels on these products, the label is wrong."],
        "ask": [
            "Could you please put new labels on the products below? The current label is wrong."
        ],
    },
    {
        "type": ["Ombundelverzoek", "ompakverzoek"],
        "category": "Value added services",
        "sub": "Re-pack",
        "lvb_only": True,  # the Own guideline has no template for this type
        "share": 0.05,
        "codes": ["Repacked"],
        "nl": ["Graag de onderstaande artikelen ompakken naar losse stuks."],
        "en": ["Please repack the products below into single units."],
        "ask": ["Could you please repack the products below into single units?"],
    },
    {
        "type": ["Retouren", "retour"],
        "category": "Returns",
        "sub": "Return question",
        "share": 0.08,
        "codes": ["Return processed", "Return not found"],
        "nl": [
            "De retour van de klant is nog niet verwerkt.",
            "Partner vraagt waar de retourzending is gebleven.",
        ],
        "en": ["The customer return has not been processed yet."],
        "ask": [
            "Could you please check if the return of the products below came in and was booked?"
        ],
    },
    {
        "type": ["Inbound vragen"],
        "category": "Inbound",
        "sub": "Inbound question",
        "share": 0.06,
        "codes": ["Information given"],
        "nl": ["Wanneer wordt deze levering ingeboekt?", "Graag de status van deze inbound."],
        "en": ["When will this delivery be booked in?"],
        "ask": [
            "Could you please check the status of this delivery and when it will be booked in?"
        ],
        "own_only": True,
    },
    {
        "type": ["Ander", "anders"],
        "category": "Other",
        "sub": "General question",
        "share": 0.05,
        "codes": ["Information given"],
        "nl": [
            "Ik heb een vraag over de onderstaande artikelen.",
            "Graag even kijken naar dit verzoek.",
        ],
        "en": ["I have a question about the products below."],
        "ask": ["Could you please have a look at the request below and let me know what you find?"],
    },
]
# the Operator Group the made-up agents save: the compound names of lists/warehouses.py
SITES = {"BFC1": "BFC", "BFC2": "BFC 2", "BFC XL": "BFC XL"}
SITE_SPELLINGS = {
    "BFC1": ["BFC1", "bfc1", "BFC 1"],
    "BFC2": ["BFC2", "BFC 2"],
    "BFC XL": ["BFC XL", "BFCXL", "bfc-xl"],
}


def pick(rng, items):
    """One item of a list, chosen by the random generator."""
    return items[rng.integers(len(items))]


def one_ticket(rng, i, created, products, sellers, suppliers):
    """Invent one ticket: the row of the ticket list, the first email, the trail and the agent's ask."""
    shares = np.array([r["share"] for r in REQUESTS])
    req = REQUESTS[rng.choice(len(REQUESTS), p=shares / shares.sum())]
    own = req.get("own_only") or (not req.get("lvb_only") and rng.random() < 0.35)
    site = pick(rng, list(SITES))
    english = rng.random() < 0.08
    shape = rng.choice(["form", "free", "reply", "mailbox"], p=[0.78, 0.12, 0.05, 0.05])
    codes = list(rng.choice(products, size=int(rng.integers(1, 5)), replace=False))
    person = f"PERSON_{int(rng.integers(1, 400))}"
    operator = f"OPERATOR_{int(rng.integers(1, 11))}"
    seller = pick(rng, sellers)
    supplier = pick(rng, suppliers)
    ask = pick(rng, req["en"] if english else req["nl"])
    subject = f"{req['type'][0]} {site}" if shape != "reply" else f"RE: {req['type'][0]} {codes[0]}"

    lines = []
    if shape in ("form", "reply"):
        lines.append(f"Type verzoek: {pick(rng, req['type'])}")
        lines.append(f"Locatie: {pick(rng, SITE_SPELLINGS[site])}")
        if own:
            lines.append("Owner: BOL")
            if rng.random() < 0.9:
                lines.append(f"Leverancier: {supplier}")
        elif rng.random() < 0.92:  # some senders forget the Seller ID, as in real life
            lines.append(f"Seller ID: {seller}")
        lines.append(f"Probleembeschrijving: {ask}")
    else:
        lines.append(("Hello, " if english else "Hoi, ") + ask)
        lines.append(f"Locatie {site}.")
    for code in codes:
        lines.append(f"{code} - {int(rng.integers(1, 30))} stuks")
    if rng.random() < 0.45:
        lines.append(f"Aantal beschadigd: {ZERO_CODE}")
    sender = f"Inbound desk {site}" if shape == "mailbox" else person
    stamp = f"{created:%d-%m-%Y} {created.hour}:{created:%M}"
    email = "\n".join(
        [f"{stamp} {sender}:", f"Onderwerp: {subject}", *lines, "Met vriendelijke groet,", sender]
    )

    # the saved values, with a little noise: the same kind of email does not always get the same label
    category, sub = req["category"], req["sub"]
    if rng.random() < 0.03:
        other = pick(rng, REQUESTS)
        category, sub = other["category"], other["sub"]
    completed = created + pd.Timedelta(hours=int(rng.integers(2, 120)))
    agent_ask = pick(rng, req["ask"])
    first_msg = "\n".join(
        [
            "Hi colleague,",
            agent_ask,
            f"Locatie: {site}",
            *[f"{c}" for c in codes],
            "Thanks,",
            operator,
        ]
    )
    trail = "\n".join(
        [
            f"{completed:%d-%m-%Y %H:%M} {operator}:",
            "Afgehandeld, de partner is op de hoogte gebracht.",
            f"{created + pd.Timedelta(hours=1):%d-%m-%Y %H:%M} {operator}:",
            first_msg,
        ]
    )
    row = {
        "Call Number": f"M0000 {i:04d}",
        "Date/time of creation": created,
        "Completion Date": completed,
        "Brief description": subject,
        "Category": category,
        "Subcategory": sub,
        "Call Type": "Own" if own else "LVB",
        "Operator Group": SITES[site],
        "Suppliers.SupplierID": supplier if own else f"{seller}-r",
        "Closure Code": pick(rng, req["codes"]),
        "Status": "Closed",
        "Site": site,
    }
    return row, email, trail, first_msg


def main(argv=None):
    """Write the made-up folder and print what to do next."""
    ap = argparse.ArgumentParser(prog="ceva-made-up-data", description=__doc__.splitlines()[0])
    ap.add_argument(
        "--out", default=str(MADE_UP_DIR), help="folder to write (default: made_up_data)"
    )
    ap.add_argument("--tickets", type=int, default=2000, help="how many made-up tickets (2000)")
    ap.add_argument("--seed", type=int, default=42, help="the same seed gives the same files")
    a = ap.parse_args(argv)
    out = Path(a.out)
    rng = np.random.default_rng(a.seed)

    # a fixed pool of made-up products, sellers and suppliers, so they come back in later tickets
    products = [f"ITEM1{n:08d}" for n in rng.choice(10**8, size=400, replace=False)]
    sellers = [str(9100000 + n) for n in range(1, 41)]
    suppliers = [str(90000 + n) for n in range(1, 16)]

    # creation times on working days between 7:00 and 18:00, in time order
    days = pd.bdate_range(FIRST_DAY, LAST_DAY)
    when = sorted(
        days[rng.integers(len(days))] + pd.Timedelta(minutes=int(rng.integers(7 * 60, 18 * 60)))
        for _ in range(a.tickets)
    )
    rows, text, first = [], [], []
    for i, created in enumerate(when, start=1):
        row, email, trail, first_msg = one_ticket(rng, i, created, products, sellers, suppliers)
        rows.append(row)
        text.append({"naam": row["Call Number"], "verzoek": email, "actie": trail})
        first.append(
            {
                "Call Number": row["Call Number"],
                "split": "learn" if created < TEST_START else "test",
                "Subcategory": row["Subcategory"],
                "email_body_masked": mask(clean_email(email)["body"])[0],
                "first_msg": first_msg,
                "first_msg_masked": mask(first_msg)[0],
            }
        )

    files = {
        "tickets": out / "01 Tickets" / "2026-10-05 Logged tickets 2025-2026 (with Site).xlsx",
        "text": out
        / "02 Request and Action text"
        / "2026-10-03 Requests-actions 2025-2026 (anonymized, UTF-8).csv",
        "suppliers": out / "03 Reference" / "Suppliers V2.xlsx",
        "first": out / "11 First message to colleague" / "first_message_to_colleague.parquet",
    }
    for path in files.values():
        path.parent.mkdir(parents=True, exist_ok=True)
    with pd.ExcelWriter(files["tickets"]) as writer:
        pd.DataFrame(rows).to_excel(writer, sheet_name="first line call", index=False)
    pd.DataFrame(text).to_csv(files["text"], index=False, encoding="utf-8-sig")
    names = [
        {"Supplier number": f"{s}-r", "Supplier name": f"{s}-r Made-up Partner {s[-2:]} BV"}
        for s in sellers
    ]
    names += [
        {"Supplier number": s, "Supplier name": f"Made-up Supplier {s[-2:]} NV"} for s in suppliers
    ]
    pd.DataFrame(names).to_excel(files["suppliers"], index=False)
    pd.DataFrame(first).to_parquet(files["first"], index=False)

    test = sum(r["Date/time of creation"] >= TEST_START for r in rows)
    print(f"Made-up data written to {out}")
    print(f"  {len(rows)} tickets from {FIRST_DAY:%d %b %Y} to {when[-1]:%d %b %Y}")
    print(f"  {len(rows) - test} to learn from, {test} to test on (from {TEST_START:%d %b %Y})")
    print("Next, in this PowerShell window:")
    print(f'  $env:CEVA_DATA_DIR = "{out}"')
    print("  uv run ceva-build")
    return 0


if __name__ == "__main__":
    sys.exit(main())

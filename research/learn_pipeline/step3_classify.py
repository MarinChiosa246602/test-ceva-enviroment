"""Try step 3 of the engine (classify and stream_from_form) on MADE-UP emails. No CEVA data is used.

Run from the top folder of the repository:  uv run python research/learn_pipeline/step3_classify.py
Add your own email to EMAILS and run it again.
"""

from ceva_helper.core.pipeline import classify, clean_email, read_form

EMAILS = {
    "1 LVB form": "10-10-2026 09:15 PERSON_000:\nOnderwerp: Partnervraag\n"
    "Type verzoek: Hermetingsverzoek\nLocatie: BFC2\nSeller ID: 1234567\nITEM000000111 2x",
    "2 Own form (Owner BOL)": "10-10-2026 09:20 PERSON_000:\nOnderwerp: Input DC\n"
    "Type verzoek: Voorraadcontrole\nLocatie: BFC1\nOwner: BOL\nITEM000000222",
    "3 Own form (supplier line)": "10-10-2026 09:25 PERSON_000:\nOnderwerp: Input DC\n"
    "Type verzoek: Inbound vragen\nLocatie: BFC XL\nLeverancier: 54321",
    "4 Type not in the guideline": "10-10-2026 09:30 PERSON_000:\nOnderwerp: Input DC\n"
    "Type verzoek: Hermeting\nLocatie: BFC1\nOwner: BOL\nITEM000000333",
    "5 Carrier": "10-10-2026 09:35 DHL Express:\nOnderwerp: Delivery update\nYour shipment was delivered.",
    "6 Warehouse mailbox": "10-10-2026 09:40 BFC2 Inbound:\nOnderwerp: Stock list\nSee the list below.",
    "7 Reply": "10-10-2026 09:45 PERSON_000:\nOnderwerp: RE: Partnervraag\nThanks, any news?",
    "8 Free text": "10-10-2026 09:50 PERSON_000:\nOnderwerp: Question\nCan you check the stock of ITEM999999444?",
}

for name, email in EMAILS.items():
    parts = clean_email(email)  # step 2 (piece 2)
    form = read_form(parts["body"])  # step 4a (piece 3)
    kind = classify(parts, form)  # step 3 (this piece)
    print(f"{name:28s} sender={parts['sender']!r:16s} -> {kind}")

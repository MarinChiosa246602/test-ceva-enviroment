"""Try step 2 of the engine (clean_email) on a MADE-UP email. No CEVA data is used.

Run from the top folder of the repository:  uv run python research/learn_pipeline/step2_clean_email.py
Change the email below and run it again to see what changes.
"""

from ceva_helper.core.pipeline import (
    LABEL_TO_FIELD,
    WINDOW_DAYS,
    clean_email,
)

# ---- the setup: what the engine learned from registry.yaml
print("How many label spellings the engine knows:", len(LABEL_TO_FIELD))
for label in ["locatie", "warehouse", "site", "seller id", "leverancier"]:
    print(f"  '{label}' means the field '{LABEL_TO_FIELD[label]}'")
print("History window in days:", WINDOW_DAYS)

# ---- step 2: clean one made-up email
email = """10-10-2026 09:15 PERSON_000:
Onderwerp: Partnervraag
Type verzoek: Hermetingsverzoek
Locatie: BFC2
Seller ID: 1234567
ITEM000000111 2x
Met vriendelijke groet,
Partnerservice"""

parts = clean_email(email)
print("\nWhat clean_email() gives back:")
for name, value in parts.items():
    print(f"  {name:8s} = {value!r}")

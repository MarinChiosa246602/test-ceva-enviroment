"""Try step 4a of the engine (read_form and product_codes) on MADE-UP email bodies. No CEVA data is used.

Run from the top folder of the repository:  uv run python research/learn_pipeline/step4a_read_form.py
Change the bodies below and run it again to see what changes.
"""

from ceva_helper.core.pipeline import (
    LABEL_LINE,
    product_codes,
    read_form,
)

# Example A: the body that clean_email() gave us in the last step
body_a = "Type verzoek: Hermetingsverzoek\nLocatie: BFC2\nSeller ID: 1234567\nITEM000000111 2x"

# Example B: harder. Stars around a label, a value on the NEXT line, a label the registry does not know,
# the same product twice, and a made-up "zero code"
body_b = (
    "*Type verzoek*: Voorraadcheck\n"
    "Warehouse:\n"
    "BFC XL\n"
    "Aantal: 3\n"
    "ITEM000000222\n"
    "ITEM000000222\n"
    "ITEM000000333\n"
    "ITEM000000999"
)

print("Does a line look like 'Label: value'?")
for line in ["Locatie: BFC2", "*Type verzoek*: Voorraadcheck", "Warehouse:", "ITEM000000111 2x"]:
    m = LABEL_LINE.match(line)
    print(f"  {line!r:36s} ->", f"label={m.group(1)!r}, value={m.group(2)!r}" if m else "no")

for name, body in [("A", body_a), ("B", body_b)]:
    print(f"\nExample {name}: read_form() gives back:")
    for field, info in read_form(body).items():
        print(f"  {field:10s} value={info['value']!r:22s} evidence={info['evidence']!r}")
    print("  product_codes():", product_codes(body, zero_code="ITEM000000999"))

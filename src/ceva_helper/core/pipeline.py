"""The engine of the CEVA ticket helper.

Every step is a plain function: text in, small dict out. The same functions run on the
simulated TOPdesk, on a pasted email and on tickets read from TOPdesk (read-only).
Nothing here sends, refuses or writes into TOPdesk.
"""

import os
import re

import pandas as pd
import yaml

from ceva_helper.core.settings import REGISTRY_FILE
from ceva_helper.lists import warehouses

REGISTRY = yaml.safe_load(REGISTRY_FILE.read_text(encoding="utf-8"))
WINDOW_DAYS = REGISTRY["history"]["window_days"]

# ---------------------------------------------------------------- the text-mode switch
# export = the text of CEVA's anonymised export: products are ITEM tokens, people are PERSON or
#          NAME tokens. The rules, the models and every score were made on this text. Default.
# live   = text as it sits in TOPdesk: products are 13-digit numbers, senders have real names.
# Set it with the environment variable CEVA_TEXT_MODE before this module is imported, or set
# pipeline.TEXT_MODE in the running program. The functions read it each time they are called.
TEXT_MODES = ("export", "live")
TEXT_MODE = (os.environ.get("CEVA_TEXT_MODE") or "").strip().lower() or "export"
if TEXT_MODE not in TEXT_MODES:
    raise ValueError(
        f"CEVA_TEXT_MODE is '{TEXT_MODE}', but it must be 'export' or 'live' (empty means export)"
    )


def require_export_mode(script_name="this script"):
    """Stop a script that builds or trains when the switch is not on 'export'.

    The store and the models must be learned from export text only. In live mode a build or a
    training would read the export the wrong way and overwrite the data folder with the result.
    """
    if TEXT_MODE != "export":
        raise SystemExit(
            f"{script_name} learns from the export text only, but CEVA_TEXT_MODE is '{TEXT_MODE}'. "
            "Unset CEVA_TEXT_MODE (or set it to export) and start again. Nothing was changed."
        )


# label spelling -> field name
LABEL_TO_FIELD = {}
for field, spec in REGISTRY["fields"].items():
    for label in spec.get("labels", []):
        LABEL_TO_FIELD[label] = field

# ---------------------------------------------------------------- step 2: clean the email
HEADER = re.compile(r"^\s*(\d{2}-\d{2}-\d{4} \d{1,2}:\d{2}) (.{1,80}?):[ \t]*\n")
HEADER_FIELDS = {
    "datum verzonden": "sent",
    "sent": "sent",
    "naar": "to",
    "to": "to",
    "cc": "cc",
    "onderwerp": "subject",
    "subject": "subject",
}
SIGNATURE = re.compile(
    r"(?im)^\s*(met vriendelijke groet|vriendelijke groet|kind regards|best regards|mvg\b|groet,)"
)
NOISE = re.compile(
    "|".join(
        [
            r"^\[https?://\S+\]$",
            r"^\?$",
            r"^(www\.)?bol(\.com)?$",
            r"^bol partnerservices?$",
            r"^openingstijden partnerservice:?$",
            r"^ma-vrij:.*uur$",
            r"^je kunt je vraag ook via de chat",
            r"^meer informatie en nieuws over verkopen",
            r"^de winkel van ons allemaal",
        ]
    ),
    re.IGNORECASE,
)


def clean_email(raw):
    """Split the first email into header parts and a clean body (signature, footer, logos removed)."""
    parts = {"logged": "", "sender": "", "sent": "", "to": "", "cc": "", "subject": ""}
    m = HEADER.match(raw)
    if m:
        parts["logged"], parts["sender"] = m.group(1), m.group(2).strip()
        raw = raw[m.end() :]
    body = []
    for i, line in enumerate(raw.split("\n")):
        h = re.match(r"^\s*([A-Za-z ]{2,16}):\s?(.*)$", line)
        if i < 8 and h and h.group(1).strip().lower() in HEADER_FIELDS:
            parts[HEADER_FIELDS[h.group(1).strip().lower()]] = h.group(2).strip()
            continue
        if SIGNATURE.match(line):
            break
        if NOISE.match(line.strip()):
            continue
        body.append(line.rstrip())
    parts["body"] = re.sub(r"\n{3,}", "\n\n", "\n".join(body).strip())
    return parts


# ---------------------------------------------------------------- step 4a: read the form lines
LABEL_LINE = re.compile(r"^[ \t*]*([A-Za-z][A-Za-z /().+&-]{1,45}?)[ \t*]*:[ \t]*(.*?)[ \t]*$")
ITEM = re.compile(r"\bITEM\d{9}\b")
RAW_EAN = re.compile(r"(?<!\d)\d{13}(?!\d)")
# live mode reads both kinds of product code, in the order they appear in the text
LIVE_CODE = re.compile(ITEM.pattern + "|" + RAW_EAN.pattern)


def read_form(body):
    """Find every 'Label: value' line and map it to a registry field.

    Keeps the line as evidence. If the value is not on the label line, the next text line
    (that is not another label) is the value.
    """
    found = {}
    lines = body.split("\n")
    for i, line in enumerate(lines):
        m = LABEL_LINE.match(line)
        if not m:
            continue
        field = LABEL_TO_FIELD.get(m.group(1).strip().lower())
        if not field or field in found:
            continue
        value, evidence = m.group(2).strip(), line.strip()
        if not value:
            for nxt in lines[i + 1 : i + 4]:
                if not nxt.strip():
                    continue
                if not LABEL_LINE.match(nxt):
                    value, evidence = nxt.strip(), line.strip() + " / " + nxt.strip()
                break
        found[field] = {"value": value, "evidence": evidence[:120]}
    return found


def product_codes(text, zero_code=None):
    """Product codes in the order they appear, each once (the zero code is not a product).

    Export mode: ITEM tokens only.
    Live mode: ITEM tokens and 13-digit numbers. A number that starts with 29500 is a bol SKU,
    not a product, and a number of only zeros is a placeholder; both are left out.
    Limit of live mode: any other 13-digit number (an order number, say) counts as a product,
    and a product number written with spaces or with 8, 12 or 14 digits is missed.
    """
    if TEXT_MODE == "live":
        found = dict.fromkeys(LIVE_CODE.findall(text))
        return [c for c in found if c != zero_code and not c.startswith("29500") and c.strip("0")]
    codes = [c for c in dict.fromkeys(ITEM.findall(text)) if c != zero_code]
    return codes


# ---------------------------------------------------------------- step 3: what kind of email
REPLY = re.compile(r"(?i)^\s*(re|fw|fwd|antw|doorst)\s*:")


def stream_from_form(form):
    """Read the stream (LVB or Own) from the form lines. Returns (stream, reason) or (None, None)."""
    owner = form.get("owner", {}).get("value", "").lower()
    if owner.startswith("bol"):
        return "Own", "rule: Owner is BOL"
    if form.get("seller_id", {}).get("value"):
        return "LVB", "rule: Seller ID line"
    if form.get("supplier", {}).get("value"):
        return "Own", "rule: Leverancier / Supplier ID line"
    return None, None


def classify(parts, form):
    """Decide the kind of email, and for a bol form which template it uses."""
    sender, subject = parts["sender"].lower(), parts["subject"]
    raw_type = form.get("type", {}).get("value", "")
    template = (
        REGISTRY["type_aliases"].get(raw_type.lower().strip(" .*"), None) if raw_type else None
    )
    stream, _ = stream_from_form(form)
    # Export text: the letters anywhere in the sender. Live text has real names, so there
    # 'dhl' must be a word of its own (a name that only holds the letters is not DHL).
    if re.search(r"\bdhl\b", sender) if TEXT_MODE == "live" else "dhl" in sender:
        return {"kind": "Carrier message (DHL)", "template": None, "stream": stream}
    if TEXT_MODE == "live":
        # Live text has real sender names, so the name says nothing. A Type line wins: a bol form
        # is a bol form whoever sent it. Without a Type line, the sender is a mailbox only when
        # it holds a name from the 'mailboxes' list in registry.yaml.
        known = [str(m).lower() for m in REGISTRY.get("mailboxes") or [] if m]
        mailbox = not raw_type and any(m in sender for m in known)
    else:
        # Export text: a person is a PERSON_ or NAME_ token, every other sender is a mailbox.
        mailbox = bool(sender) and not (sender.startswith("person_") or "name_" in sender)
    if mailbox:
        return {"kind": "Warehouse or system mailbox", "template": None, "stream": stream}
    if raw_type:
        if template and stream and template in REGISTRY["templates"].get(stream.upper(), {}):
            return {"kind": f"bol template ({stream})", "template": template, "stream": stream}
        return {
            "kind": "bol template, type not in the guideline",
            "template": None,
            "stream": stream,
            "unknown_type": raw_type,
        }
    if REPLY.match(subject):
        return {"kind": "Reply or forward", "template": None, "stream": stream}
    if "input dc" in subject.lower():
        return {"kind": "bol request without type line", "template": None, "stream": stream}
    return {"kind": "Free text request", "template": None, "stream": stream}


# ---------------------------------------------------------------- step 4b: propose the TOPdesk fields
def norm_location(value):
    """'BFC XL', 'bfc-xl' and 'BFCXL' all become 'BFCXL', so one spelling difference does not block a proposal."""
    return re.sub(r"[^A-Z0-9]", "", (value or "").upper())


# CEVA's warehouse list (src/ceva_helper/lists/warehouses.py) as spelling -> compound name (= Operator Group).
# It is looked at before the site spellings learned from earlier tickets.
WAREHOUSE_SPELLINGS = warehouses.spellings()


def propose_fields(form, kind, lookups):
    """Propose TOPdesk fields with their source; None means 'no suggestion'.

    Operator Group: the Locatie line is looked up in CEVA's warehouse list first, then in the
    site spellings learned from earlier tickets (lookups["site"]).
    """
    props = {}
    raw_type = form.get("type", {}).get("value", "").lower().strip()
    if raw_type and raw_type in lookups["category"]:
        props["Category"] = (
            lookups["category"][raw_type],
            "rule: Type verzoek -> most common Category",
            form["type"]["evidence"],
        )
    if raw_type and raw_type in lookups["subcategory"]:
        props["Subcategory"] = (
            lookups["subcategory"][raw_type],
            "rule: Type verzoek -> most common Subcategory",
            form["type"]["evidence"],
        )
    loc = norm_location(form.get("location", {}).get("value", ""))
    if loc and loc in WAREHOUSE_SPELLINGS:
        props["Operator Group"] = (
            WAREHOUSE_SPELLINGS[loc],
            "rule: Locatie -> CEVA warehouse list",
            form["location"]["evidence"],
        )
    elif loc and loc in lookups["site"]:
        props["Operator Group"] = (
            lookups["site"][loc],
            "rule: Locatie -> site queue",
            form["location"]["evidence"],
        )
    stream, why = stream_from_form(form)
    if stream:
        src = form.get("owner") or form.get("seller_id") or form.get("supplier")
        props["Call Type"] = (stream, why, src["evidence"])
    if stream == "LVB" and form.get("seller_id", {}).get("value"):
        first = re.search(r"\d{3,8}", form["seller_id"]["value"])
        digits = first.group(0) if first else ""
        if digits:
            props["Supplier"] = (
                f"{digits}-r",
                "rule: Seller ID + '-r'",
                form["seller_id"]["evidence"],
            )
    elif stream == "Own" and form.get("supplier", {}).get("value"):
        first = re.search(r"\d{3,8}", form["supplier"]["value"])
        digits = first.group(0) if first else ""
        if digits:
            props["Supplier"] = (digits, "rule: Leverancier number", form["supplier"]["evidence"])
    return props


# ---------------------------------------------------------------- step 4c: supplier list check
def check_supplier(form, proposals, supplier_list):
    """Look the supplier up in the supplier list (number -> name), or the name up (name -> number).

    supplier_list: DataFrame with supplier_id, supplier_name. Returns None if there is nothing
    to check.
    """
    if supplier_list is None:
        return None
    by_id = dict(zip(supplier_list["supplier_id"], supplier_list["supplier_name"], strict=False))
    by_name = dict(
        zip(supplier_list["supplier_name"].str.lower(), supplier_list["supplier_id"], strict=False)
    )
    if "Supplier" in proposals:
        number = str(proposals["Supplier"][0]).lower()
        if number in by_id:
            return {"status": "known", "supplier_id": number, "supplier_name": by_id[number]}
        return {
            "status": "not in the supplier list, please check",
            "supplier_id": number,
            "supplier_name": None,
        }
    for field in ["supplier", "seller_id"]:
        text = form.get(field, {}).get("value", "").strip().lower()
        if text and text in by_name:
            return {
                "status": "found by name",
                "supplier_id": by_name[text],
                "supplier_name": form[field]["value"],
            }
    return None


# ---------------------------------------------------------------- step 5: template check
def template_check(kind, form, codes):
    """Which required fields of the template are present. Advice only: never refuses."""
    if not kind.get("template"):
        return {"template": None, "checks": [], "complete": None}
    spec = REGISTRY["templates"][kind["stream"].upper()][kind["template"]]
    checks = []
    for field in spec["required"]:
        present = bool(codes) if field == "products" else bool(form.get(field, {}).get("value"))
        checks.append({"field": field, "present": present, "level": "advice"})
    return {
        "template": f"{kind['stream']} - {kind['template']}",
        "checks": checks,
        "complete": all(c["present"] for c in checks),
    }


# ---------------------------------------------------------------- step 6: product history (60 days)
def history_for(codes, call_number, at_time, lines, window_days=WINDOW_DAYS):
    """For each product code: other tickets answered in the window before at_time, and tickets still open."""
    out = []
    start = at_time - pd.Timedelta(days=window_days)
    for pos, code in enumerate(codes, 1):
        rows = lines.get(code)
        if rows is None:
            out.append(
                {
                    "position": pos,
                    "code": code,
                    "answered": 0,
                    "last_call": None,
                    "last_date": None,
                    "last_closure": None,
                    "open_calls": [],
                }
            )
            continue
        rows = rows[rows["Call Number"] != call_number]
        answered = rows[(rows["completed"] >= start) & (rows["completed"] < at_time)]
        still_open = rows[
            (rows["created"] < at_time) & (rows["completed"].isna() | (rows["completed"] > at_time))
        ]
        last = answered.sort_values("completed").iloc[-1] if len(answered) else None
        out.append(
            {
                "position": pos,
                "code": code,
                "answered": len(answered),
                "last_call": None if last is None else last["Call Number"],
                "last_date": None if last is None else last["completed"],
                "last_closure": None if last is None else last["Closure Code"],
                "open_calls": list(still_open["Call Number"]),
            }
        )
    return out


# ---------------------------------------------------------------- all steps for one ticket
def run(ticket, lookups, lines, zero_code, supplier_list=None, field_model=None):
    """Run steps 2 to 6 on one ticket and return every result in one dict.

    ticket: one row of the simulated TOPdesk (Call Number, request, created, ...).
    field_model: optional trained FieldModel (field_model.py); without it, Category and
    Subcategory come from the rules only.
    """
    parts = clean_email(ticket["request"])
    form = read_form(parts["body"])
    codes = product_codes(parts["body"], zero_code)
    kind = classify(parts, form)
    props = propose_fields(form, kind, lookups)
    choices, guess = {}, None
    # step 4b+: our rules and the field models check each other ("B with C")
    if field_model is not None:
        props, choices, guess = field_model.apply(props, parts, form)
    supplier = check_supplier(form, props, supplier_list)
    check = template_check(kind, form, codes)
    hist = history_for(codes, ticket["Call Number"], ticket["created"], lines)
    return {
        "parts": parts,
        "form": form,
        "codes": codes,
        "kind": kind,
        "proposals": props,
        "choices": choices,
        "model": guess,
        "supplier": supplier,
        "check": check,
        "history": hist,
    }

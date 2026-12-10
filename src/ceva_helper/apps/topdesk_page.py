"""TOPdesk-style READ-ONLY demo page: test tickets from the API with the helper's proposals.

The test tickets are read through the TOPdesk API and shown with the five fields as the helper
would pre-fill them. One ticket at a time, on this laptop only.

Run it in the code folder (the one with pyproject.toml), in a plain PowerShell window:

    $env:CEVA_DATA_DIR = '<data folder that holds folder 10>'   # optional, see below
    uv run ceva-topdesk-page

(ceva-topdesk-page starts Streamlit with --server.address 127.0.0.1 --browser.gatherUsageStats
false --server.headless true built in; see apps/launch.py.)

Without a data folder the rules come from src/ceva_helper/core/rules/learned_rules.json. The
field models need folder 10 of the data folder. CEVA's supplier list comes from the file named in
CEVA_SUPPLIER_FILE, else from src/ceva_helper/lists/suppliers.py when it is filled, else from
folder 03 Reference of the data folder (see lists/supplier_names.py).

Then open the page in a PRIVATE browser window. In the sidebar: the API address, the login
name, the application token, then "Read the tickets".

API ONLY: with CEVA_API_ONLY=1 set in the window, the page uses no local data at all: the rules
come from the rules file (never helper_store.sqlite in the data folder), and the supplier list,
the field models and the draft are off. The tickets then come from the API only:

    $env:CEVA_API_ONLY = "1"
    uv run ceva-topdesk-page

Promises kept (the same code as ceva-topdesk-test): GET requests only, the nine fields
of --no-id (never the caller), nothing written to disk (everything stays in memory and is
gone when you press "Forget" or stop the page), the draft message is off unless ticked, the field models
are off unless ticked (only if CEVA agreed), the product history is empty.
"""

import sys

sys.dont_write_bytecode = (
    True  # before the helper imports, so this page writes no __pycache__ files
)

import html  # noqa: E402  (the line above must come first)
import os  # noqa: E402
import re  # noqa: E402
import types  # noqa: E402

import streamlit as st  # noqa: E402

from ceva_helper.apps import login  # noqa: E402
from ceva_helper.core import pipeline  # noqa: E402
from ceva_helper.core.settings import draft_server_problem  # noqa: E402
from ceva_helper.lists.supplier_names import load_supplier_names  # noqa: E402
from ceva_helper.topdesk import live_scores  # noqa: E402
from ceva_helper.topdesk import readonly_test as td  # noqa: E402

# CEVA_API_ONLY=1: tickets from the API only, no local data (see the top of this file)
API_ONLY = (os.environ.get("CEVA_API_ONLY") or "").strip() == "1"
FIELDS = td.FIELDS[1:]  # the nine fields of --no-id: never 'id', never the caller
LABEL_PATHS = {
    "Category": "/incidents/categories",
    "Subcategory": "/incidents/subcategories",
    "Call Type": "/incidents/call_types",
    "Operator Group": "/incidents/operatorgroups/lookup",
}

st.set_page_config(page_title="Helper demo (read-only)", layout="wide")
login.gate()  # on a server: only a password box until the right password is typed
st.markdown(
    """
<style>
.banner {background:#fff4e5;border:1px solid #f0b46c;color:#5a3b00;padding:6px 10px;
  border-radius:6px;margin-bottom:8px;font-size:0.9rem;}
.tdhead {background:#1f4e79;color:#fff;padding:8px 12px;border-radius:6px 6px 0 0;}
.tdhead .num {font-weight:700;font-size:1.1rem;margin-right:12px;}
.tdbody {border:1px solid #c9d1da;border-top:none;padding:10px;border-radius:0 0 6px 6px;}
.mail {white-space:pre-wrap;font-family:Consolas,monospace;font-size:0.85rem;
  background:#f7f9fb;border:1px solid #dde3ea;padding:8px;height:430px;overflow-y:auto;}
.fld {border:1px solid #c9d1da;border-radius:4px;padding:6px 8px;margin-bottom:8px;}
.fld .lab {font-size:0.75rem;color:#55606c;}
.fld .val {font-weight:600;font-size:1rem;}
.fld .src {font-size:0.75rem;color:#1f6f3f;}
.fld .saved {font-size:0.75rem;color:#55606c;}
.fld .warn {font-size:0.75rem;color:#a33;}
.none {color:#888;font-weight:400;}
</style>
""",
    unsafe_allow_html=True,
)
st.markdown(
    '<div class="banner"><b>Read-only demo.</b> Nothing is saved and nothing is changed in '
    "TOPdesk. Please do not take screenshots. Open this page in a private browser window.</div>",
    unsafe_allow_html=True,
)


def esc(value):
    """Text made safe for the page (ticket text is never read as HTML)."""
    return html.escape("" if value is None else str(value))


def their_labels(reader):
    """TOPdesk's own label lists (normalised names), or None when a list cannot be read."""
    out = {}
    for field, path in LABEL_PATHS.items():
        status, data = reader.get(path)
        if isinstance(data, dict):
            data = data.get("results")
        if status != 200 or not isinstance(data, list):
            out[field] = None
            continue
        out[field] = {td.norm(td.name_of(item)) for item in data} - {""}
    return out


def read_all(base, user, token, text_mode, use_fake, date_from, date_to, field_models):
    """Read the tickets (GET only) and run the helper on each, in memory. Returns the state."""
    pipeline.TEXT_MODE = text_mode  # the switch, for every helper function in this process
    os.environ["CEVA_TEXT_MODE"] = text_mode
    if API_ONLY:  # no local data: the rules file only, no supplier list, no field models
        lookups, zero_code, settings = live_scores.load_rules_only()
        names, names_note = None, "API only: no supplier list"
        field_models = False
    else:
        lookups, zero_code, settings = td.load_store()
        names, names_note = load_supplier_names()
    model = td.load_field_model(settings) if field_models else None
    fake = None
    try:
        if use_fake:
            # made-up tickets, rehearsal only
            from ceva_helper.topdesk.fake_server import FakeTopdesk

            fake = FakeTopdesk(text_mode, lookups).start()
            reader = td.Reader(fake.base_url, fake.user, fake.token)
            ns = types.SimpleNamespace(dry_run=True, date_from=None, date_to=None)
        else:
            user, token = live_scores.login_parts(user, token)  # spaces from a paste removed
            reader = td.Reader((base or "").strip(), user, token)
            ns = types.SimpleNamespace(
                dry_run=False, date_from=date_from or None, date_to=date_to or None
            )
        start_iso, end_iso, _, _ = td.date_window(ns)
        td.login_check(reader)
        labels = their_labels(reader)
        tickets, _info = td.list_tickets(
            reader, start_iso, end_iso, live_scores.PAGE_SIZE, 500, False, FIELDS
        )
        calls = reader.calls
    finally:
        if fake is not None:
            fake.stop()
    cards = []
    bar = st.progress(0.0, text="Running the helper on each ticket (in memory)")
    for i, inc in enumerate(tickets, 1):
        card = {"inc": inc, "text": "", "created": None, "result": None, "error": None}
        try:
            ticket, _notes = td.to_ticket(inc)
            card["text"], card["created"] = ticket["request"], ticket["created"]
            card["result"] = pipeline.run(ticket, lookups, {}, zero_code, field_model=model)
        except Exception as error:  # never show the message: it could hold ticket text
            card["error"] = type(error).__name__
        cards.append(card)
        bar.progress(i / max(len(tickets), 1))
    bar.empty()
    return cards, labels, calls, lookups, zero_code, (names, names_note)


def why_empty(field, result, lookups):
    """Why the helper proposed nothing for this field: the line it needs is missing or unknown."""
    form, kind = result["form"], result["kind"]
    type_value = form.get("type", {}).get("value", "").lower().strip()
    if field in ("Category", "Subcategory"):
        if not type_value:
            return "no Type verzoek line in the email"
        table = lookups.get("category" if field == "Category" else "subcategory", {})
        if type_value not in table:
            return f"the type '{type_value}' is not in our learned rules"
        return "rule and model did not agree"
    if field == "Operator Group":
        site_raw = form.get("location", {}).get("value", "")
        if not site_raw.strip():
            return "no Locatie line in the email"
        site = pipeline.norm_location(site_raw)
        if site not in pipeline.WAREHOUSE_SPELLINGS and site not in lookups.get("site", {}):
            return (
                f"the site '{site_raw.strip()}' is not in CEVA's warehouse list "
                "(src/ceva_helper/lists/warehouses.py) or our learned site table"
            )
        return "no site rule"
    stream = kind.get("stream")
    if field == "Call Type":
        return "no Owner, Seller ID or Leverancier line, so LVB or Own is unknown"
    if field == "Supplier":
        if stream is None:
            return "LVB or Own is unknown (no Owner, Seller ID or Leverancier line)"
        line = "seller_id" if stream == "LVB" else "supplier"
        label = "Seller ID" if stream == "LVB" else "Leverancier"
        value = form.get(line, {}).get("value", "")
        if not value.strip():
            return f"no {label} line in the email (needed for {stream})"
        return f"the {label} line has no number of 3 to 8 digits"
    return ""


def hide_sender(body, sender):
    """Replace the words of the sender's name in the body by [name] before the model reads it.

    The draft's own masking hides only the export's name codes (PERSON_1), not real names.
    """
    for word in re.findall(r"[A-Za-z][A-Za-z'-]{2,}", sender or ""):
        body = re.sub(r"(?i)(?<![A-Za-z])" + re.escape(word) + r"(?![A-Za-z])", "[name]", body)
    return body


def write_draft(result, zero_code):
    """One draft for one ticket, on click only, with the local model on this laptop."""
    # the server that writes the draft: OLLAMA_URL, or VLLM_URL when CEVA_DRAFT_BACKEND is vllm
    not_local = draft_server_problem()
    if not_local:
        return {"draft": None, "problems": [not_local]}
    td.no_proxy_for_ollama()
    from ceva_helper import draft  # imported only when a draft is asked

    if not draft.draft_ready():
        return {
            "draft": None,
            "problems": ["The local AI model server or the draft model is not running"],
        }
    parts = result["parts"]
    body = hide_sender(parts["body"], parts.get("sender"))
    sub = (result["proposals"].get("Subcategory") or (None,))[0]
    try:
        return draft.first_message(body, sub, zero_code)
    except Exception as error:  # no examples file, or another problem: try without examples
        try:
            return draft.first_message(body, sub, zero_code, examples=[])
        except Exception:
            return {"draft": None, "problems": [f"the draft failed ({type(error).__name__})"]}


# ---------------------------------------------------------------- sidebar
with st.sidebar:
    st.header("Connect (read-only)")
    use_fake = st.checkbox("Use the made-up fake TOPdesk (rehearsal)", key="use_fake")
    # the keys let "Forget login and tickets" empty these boxes too
    base = st.text_input(
        "API address", placeholder="https://<host>/tas/api", disabled=use_fake, key="base_url"
    )
    user = st.text_input("Login name of the API account", disabled=use_fake, key="login_name")
    token = st.text_input("Application token", type="password", disabled=use_fake, key="api_token")
    col1, col2 = st.columns(2)
    date_from = col1.text_input("Created from (optional)", placeholder="YYYY-MM-DD")
    date_to = col2.text_input("Created to (optional)", placeholder="YYYY-MM-DD")
    text_mode = st.radio(
        "Text mode",
        ["live", "export"],
        horizontal=True,
        help="live = text as it sits in TOPdesk; export = text like the anonymised export.",
    )
    field_models = st.checkbox("Field models (only if CEVA agreed)", value=False, disabled=API_ONLY)
    st.checkbox(
        "Draft message (only with CEVA's OK)", value=False, key="draft_on", disabled=API_ONLY
    )
    st.caption("Product history: off (no earlier tickets used).")
    if API_ONLY:
        st.caption(
            "API only (CEVA_API_ONLY=1): rules from the rules file; no data folder, supplier "
            "list, field models or draft."
        )
    if st.button("Read the tickets", type="primary"):
        try:
            cards, labels, calls, lookups, zero_code, suppliers = read_all(
                base, user, token, text_mode, use_fake, date_from, date_to, field_models
            )
            st.session_state.update(
                cards=cards,
                labels=labels,
                calls=calls,
                lookups=lookups,
                zero=zero_code,
                suppliers=suppliers,
                pick=0,
            )
        except td.StopError as error:
            st.error(error.message)
        except Exception as error:  # plain message only, never details
            st.error(f"Something went wrong ({type(error).__name__}). Nothing was changed.")
    if st.button("Forget login and tickets"):
        for key in list(st.session_state.keys()):
            del st.session_state[key]
        st.rerun()

cards = st.session_state.get("cards")
if not cards:
    st.info("Fill in the sidebar and press 'Read the tickets'.")
    st.stop()

# ---------------------------------------------------------------- counts strip and picker
labels = st.session_state.get("labels") or {}
n = len(cards)
proposed = {
    f: sum(1 for c in cards if c["result"] and f in c["result"]["proposals"]) for f in td.COMPARE
}
errors = sum(1 for c in cards if c["error"])
st.caption(
    f"Tickets read: {n}. Read requests: {st.session_state.get('calls', 0)} (all GET). "
    + "Proposed: "
    + ", ".join(f"{f} {v}" for f, v in proposed.items())
    + f". Errors: {errors}."
)


def go(delta):
    """Previous / Next: move the ticket picker (runs before the page is drawn again)."""
    st.session_state["pick"] = max(0, min(n - 1, st.session_state.get("pick", 0) + delta))


idx = min(st.session_state.get("pick", 0), n - 1)
nav1, nav2, nav3 = st.columns([1, 1, 6])
nav1.button("Previous", on_click=go, args=(-1,), disabled=idx <= 0)
nav2.button("Next", on_click=go, args=(1,), disabled=idx >= n - 1)
numbers = [str(c["inc"].get("number") or f"ticket {i + 1}") for i, c in enumerate(cards)]
idx = nav3.selectbox("Ticket", range(n), key="pick", format_func=lambda i: numbers[i])
card = cards[idx]
inc, result = card["inc"], card["result"]

# ---------------------------------------------------------------- the card
created = card["created"]
when = "" if created is None or str(created) == "NaT" else f"{created:%d-%m-%Y %H:%M}"
st.markdown(
    f'<div class="tdhead"><span class="num">{esc(inc.get("number"))}</span>'
    f'{esc(inc.get("briefDescription"))} <span style="float:right">{esc(when)}</span></div>',
    unsafe_allow_html=True,
)
left, right = st.columns([3, 2])
with left:
    st.markdown("**Request** (the first email, as the helper read it)")
    st.markdown(f'<div class="mail">{esc(card["text"])}</div>', unsafe_allow_html=True)
with right:
    st.markdown("**Proposed by the helper**")
    if result is None:
        st.warning(f"The helper could not read this ticket ({card['error']}).")
    else:
        choices = result.get("choices") or {}
        for field, api in td.COMPARE.items():
            prop = result["proposals"].get(field)
            if field in choices:
                value = " / ".join(str(c) for c in choices[field] if c is not None)
                val_html = f"{esc(value)}"
                src = "two choices: rule and model disagree, the agent picks"
            elif prop is None:
                val_html = '<span class="none">- (no proposal)</span>'
                src = "why: " + why_empty(field, result, st.session_state.get("lookups") or {})
            else:
                val_html, src = esc(prop[0]), str(prop[1])
                names = (st.session_state.get("suppliers") or (None, ""))[0]
                if field == "Supplier" and names is not None:
                    mapped = names.name_for(prop[0])
                    if mapped:
                        val_html = esc(mapped)
                        src = f"{src}; number {prop[0]} found in CEVA's supplier list"
                    else:
                        src = f"{src}; number not in CEVA's supplier list, please check"
            saved = td.name_of(inc.get(api)).strip()
            warn = ""
            known = labels.get(field)
            if prop is not None and known is not None and td.norm(prop[0]) not in known:
                warn = '<div class="warn">not in this TOPdesk\'s list</div>'
            st.markdown(
                f'<div class="fld"><div class="lab">{esc(field)}</div>'
                f'<div class="val">{val_html}</div>'
                f'<div class="src">{esc(src)}</div>{warn}'
                f'<div class="saved">Saved in TOPdesk: {esc(saved) if saved else "not filled"}</div>'
                "</div>",
                unsafe_allow_html=True,
            )

if result is not None:
    kind, check = result["kind"], result["check"]
    st.markdown("---")
    c1, c2, c3 = st.columns(3)
    c1.markdown(
        f"**Kind of email:** {esc(kind.get('kind'))}  \n**Stream:** {esc(kind.get('stream') or '-')}"
    )
    if check["template"]:
        rows = ", ".join(
            f"{esc(c['field'])} {'yes' if c['present'] else 'MISSING'}" for c in check["checks"]
        )
        done = "complete" if check["complete"] else "not complete"
        c2.markdown(f"**Template:** {esc(check['template'])} ({done})  \n{rows}")
    else:
        c2.markdown("**Template:** not recognised")
    c3.markdown(f"**Products found:** {len(result['codes'])}  \nHistory check: off for this test.")
    st.markdown("---")
    st.markdown("**Message to the warehouse colleague (draft, prototype)**")
    if API_ONLY or not st.session_state.get("draft_on"):
        st.caption("Draft message: off. Tick it in the sidebar only with CEVA's OK.")
    else:
        key = f"draft_{idx}"
        if st.button("Write the draft (local model on this laptop)", key="btn_" + key):
            with st.spinner("The local model is writing the question..."):
                st.session_state[key] = write_draft(result, st.session_state.get("zero"))
        res = st.session_state.get(key)
        if res and res.get("draft"):
            st.text_area(
                "Draft (the agent edits it, then sends it; nothing is sent from here)",
                res["draft"],
                height=260,
                key="text_" + key,
            )
            st.caption(
                f"The model wrote only the question ({res.get('examples', 0)} earlier agent "
                f"example(s), {res.get('seconds', '?')} s); the lines under it are copied from the "
                "email. The sender's name was replaced by [name] first. Nothing is sent or saved."
            )
        elif res:
            st.warning(
                "No safe draft for this email ("
                + "; ".join(res.get("problems") or ["unknown"])
                + "). The agent writes the message as today."
            )

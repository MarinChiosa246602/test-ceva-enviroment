"""CEVA ticket helper: the TOPdesk view and the agent card (steps 1 to 7), on tickets from the API.

Start:  uv run ceva-app
        (it starts Streamlit with --server.address 127.0.0.1 --browser.gatherUsageStats false
        --server.headless true built in; see apps/launch.py)
Runs only on this laptop. The tickets are read through the TOPdesk API (GET requests only) and
kept in memory; no data folder is read. Each one is run through the pipeline, with the trained
Category / Subcategory model when ceva-train made one (field_model.joblib in the data folder),
else with the rules alone. The email text goes only to Ollama on this laptop (127.0.0.1), for
the meaning model and the draft.
"""

import html as htmllib
import re

import pandas as pd
import streamlit as st

from ceva_helper.apps import login, sim_api
from ceva_helper.apps.sim_history import show_history
from ceva_helper.apps.sim_live import connect_inputs, show_live_results
from ceva_helper.core.pipeline import WINDOW_DAYS, clean_email, product_codes, run
from ceva_helper.core.settings import (
    draft_buttons,
    hide_eans,
    local_ollama_only,
    one_model_at_a_time,
)
from ceva_helper.draft import draft_ready, first_message, real_first_messages

try:
    # The meaning model and the draft send the email text to Ollama: only on this laptop, never through
    # a proxy. When OLLAMA_URL points elsewhere, both stay off and the rest of the page still works.
    local_ollama_only()
    OLLAMA_NOTE = ""
except SystemExit as stop:
    OLLAMA_NOTE = str(stop)
st.set_page_config(page_title="CEVA ticket helper", layout="wide")
login.gate()  # on a server: only a password box until the right password is typed
# The ticket columns the pages show. CEVA's export has all of them. The made-up data has no
# Target date, Duration or External Number, and calls the short description "Brief description".
COLUMNS = [
    "Call Number",
    "Brief Description (Details)",
    "Date/time of creation",
    "Completion Date",
    "Target date",
    "Duration",
    "Category",
    "Subcategory",
    "Call Type",
    "Operator Group",
    "Suppliers.SupplierID",
    "External Number",
    "Closure Code",
    "Status",
    "request",
]


# ---------------------------------------------------------------- the page choice and the tickets
# Every page reads its tickets through the TOPdesk API; no local ticket file is opened. The login
# form is drawn on every page, so it stays when you change page.
PAGES = [
    "TOPdesk view (simulated)",
    "Agent card (steps 1 to 7)",
    "Results on unseen tickets",
    "Evaluation history and monitoring",
]
st.sidebar.title("Simulated TOPdesk")
page = st.sidebar.radio("Page", PAGES)
inputs = connect_inputs()
if page == "Results on unseen tickets":
    show_live_results(inputs)
    st.stop()
if page == "Evaluation history and monitoring":
    show_history(inputs)
    st.stop()

api = sim_api.connected(inputs)
if api is None:
    st.stop()
inc, lookups, settings = api["inc"], api["lookups"], api["settings"]
by_code = {}  # no product history through the API: it needs the earlier tickets of the export
suppliers = None
supplier_note = "no supplier list: Supplier stays a number"
try:  # CEVA's list from the package or a file you name, never from the API
    from ceva_helper.lists.supplier_names import load_supplier_names

    names, supplier_note = load_supplier_names()
    suppliers = names.as_frame() if names is not None else None
except Exception as error:  # a broken list must not stop the page
    supplier_note = f"the supplier list could not be read ({type(error).__name__})"
field_model, model_note = sim_api.field_model(settings)


def _no_remote_ollama(texts):
    """Used instead of Ollama when OLLAMA_URL is not this laptop: the words model then works alone."""
    raise OSError(OLLAMA_NOTE)


if field_model and OLLAMA_NOTE:
    field_model.embed_fn = _no_remote_ollama
test = inc.dropna(subset=["created"]).sort_values("created")  # every ticket read, oldest first


def not_ready_help(label, tag):
    """Why a draft button is off: its model is not in Ollama, or its vLLM server does not serve it yet."""
    if one_model_at_a_time():
        return f"{label} is not installed in Ollama yet (ollama pull {tag})."
    return f"{label} is not served by vLLM yet ({tag}): its service may still be starting or downloading the model."


def hide(text):
    """The text as it is shown: the real EANs, unless CEVA_HIDE_EANS hides every 13-digit number."""
    if not hide_eans():
        return text or ""
    return re.sub(r"(?<!\d)\d{13}(?!\d)", "[13-digit number hidden]", text or "")


# ---------------------------------------------------------------- sidebar: the tickets read from the API
st.sidebar.caption(
    f"{len(inc):,} tickets read through the TOPdesk API"
    + (" (made-up fake TOPdesk, rehearsal)" if api["fake"] else "")
    + f" ({api['calls']} GET requests), kept in memory only. Rules learned before "
    f"{settings.get('train_end')}."
)
st.sidebar.caption(
    f"Category and Subcategory: {field_model.describe()}."
    if field_model
    else f"Category and Subcategory: rules only ({model_note}). Train the model with ceva-train "
    "and restart this page."
)
if suppliers is None:
    st.sidebar.caption(f"Supplier: {supplier_note}.")
mode = st.sidebar.radio(
    "Which emails",
    [
        "One day, in order",
        "Emails with many EAN codes",
        "Find a Call Number",
        "Paste your own email",
    ],
)
if mode == "One day, in order":
    days = sorted(test["created"].dt.date.unique())
    if not days:
        st.info("None of the tickets read has a readable creation date.")
        st.stop()
    day = st.sidebar.selectbox("Day", days, index=len(days) // 2)
    todays = test[test["created"].dt.date == day]
    queue_name = f"on {day}"
elif mode == "Emails with many EAN codes":
    min_ean = st.sidebar.slider("At least this many EAN codes", 1, 20, 2)
    todays = test[test["n_ean"] >= min_ean].sort_values(
        ["n_ean", "created"], ascending=[False, True]
    )
    queue_name = f"with {min_ean} or more EAN codes (most first)"
elif mode == "Find a Call Number":
    wanted = st.sidebar.text_input("Call Number (for example M0000 0000)", "").strip().upper()
    todays = test[test["Call Number"].str.upper() == wanted]
    queue_name = f"for {wanted}" if wanted else ""
else:
    # any email: the helper treats it as a new ticket that arrives now (history = earlier tickets in the export)
    pasted = st.sidebar.text_area(
        "Paste a bol email (Dutch or English), then press Ctrl+Enter",
        height=240,
        key="pasted_email",
    )
    if pasted.strip():
        row = dict.fromkeys(inc.columns)
        row.update(
            {
                "Call Number": "PASTED",
                "request": pasted,
                "created": pd.Timestamp.now(),
                "Brief Description (Details)": "Pasted email",
                "n_ean": len(product_codes(clean_email(pasted)["body"], settings.get("zero_code"))),
                "max_gap_days": float("nan"),
            }
        )
        todays = pd.DataFrame([row])
    else:
        todays = test.iloc[0:0]
    queue_name = "(pasted)"
queue_key = (mode, queue_name)
if "i" not in st.session_state or st.session_state.get("queue_key") != queue_key:
    st.session_state.i, st.session_state.queue_key = 0, queue_key


def go(delta, last):
    """Previous / Next email: move inside the list (runs before the page is drawn again)."""
    st.session_state.i = max(0, min(last, st.session_state.i + delta))


c1, c2 = st.sidebar.columns(2)
c1.button("Previous", key="prev_side", on_click=go, args=(-1, len(todays) - 1))
c2.button("Next email", key="next_side", on_click=go, args=(1, len(todays) - 1))
if len(todays):
    st.sidebar.write(f"Email {st.session_state.i + 1} of {len(todays)} {queue_name}")
    current = todays.iloc[st.session_state.i]
    st.sidebar.caption(
        f"This email has {int(current['n_ean'])} EAN code(s)"
        + (
            f"; an EAN was checked {int(current['max_gap_days'])} days before"
            if pd.notna(current["max_gap_days"])
            else ""
        )
    )
show_truth = (
    st.sidebar.checkbox("Show what the agent really chose", value=True)
    and mode != "Paste your own email"
)

if len(todays) == 0:
    st.info(
        "No email to show. Pick a day, lower the number of EAN codes, type a Call Number of a ticket "
        "read, or paste an email in the sidebar."
    )
    st.stop()

# the same two buttons above the ticket, where they are easy to find
nav1, nav2, nav3 = st.columns([1, 1, 6])
nav1.button(
    "Previous",
    key="prev_main",
    on_click=go,
    args=(-1, len(todays) - 1),
    disabled=st.session_state.i <= 0,
    icon=":material/arrow_back:",
)
nav2.button(
    "Next email",
    key="next_main",
    on_click=go,
    args=(1, len(todays) - 1),
    disabled=st.session_state.i >= len(todays) - 1,
    icon=":material/arrow_forward:",
)
nav3.caption(f"Email {st.session_state.i + 1} of {len(todays)} {queue_name}")

# ---------------------------------------------------------------- page 0: TOPdesk-style view
if page == "TOPdesk view (simulated)":
    t = todays.iloc[st.session_state.i]
    r = run(t, lookups, by_code, settings.get("zero_code"), suppliers, field_model)
    if field_model and field_model.note:  # for example: Ollama not reachable, words model alone
        st.caption(f"Helper: {field_model.note}")
    props, sup, p = r["proposals"], r.get("supplier"), r["parts"]
    wkey = f"{t['Call Number']}_{abs(hash(t['request'])) % 10**8}"  # one key per email (also for pasted emails)
    st.markdown(
        """<style>
      .td-head {display:flex; align-items:baseline; gap:22px; margin-bottom:4px;}
      .td-num {font-size:30px; color:#3a3a3a;}
      .td-title {font-size:30px; font-weight:600; color:#222;}
      .td-tabs {border-bottom:1px solid #d9d9d9; margin:6px 0 14px 0; padding-bottom:6px; font-size:13px;}
      .td-tabs span {margin-right:30px; font-weight:600; color:#333;}
      .td-tabs span.on {color:#c0392b; border-bottom:3px solid #c0392b; padding-bottom:5px;}
      .td-sec {font-size:18px; font-weight:600; margin:10px 0 2px 0; color:#222;}
      .td-mail {background:#cde6f3; padding:16px 20px; font-size:14px; color:#1d2b36; border-radius:2px;}
      .td-mail pre {white-space:pre-wrap; font-family:inherit; margin:0;}
      .td-meta {display:flex; justify-content:space-between; color:#555; font-size:13px; margin-bottom:8px;}
      .td-help {border:1px solid #f0c36d; background:#fff8e6; padding:12px 16px; border-radius:4px; margin-top:14px; color:#222;}
    </style>""",
        unsafe_allow_html=True,
    )
    st.markdown(
        f"<div class='td-head'><span class='td-num'>{htmllib.escape(t['Call Number'])}</span>"
        f"<span class='td-title'>{htmllib.escape(hide(str(t['Brief Description (Details)'])))}</span></div>"
        "<div class='td-tabs'><span class='on'>GENERAL *</span><span>INFORMATION</span><span>LINKS</span>"
        "<span>AANVULLENDE INFORMATIE</span><span>ATTACHMENTS</span><span>AUDIT TRAIL</span></div>",
        unsafe_allow_html=True,
    )
    st.caption(
        "Simulation built from the export in the data folder. Fields marked 'Helper' are proposals: the agent checks and changes them. "
        "Nothing is saved or sent."
    )

    def options(column, proposed, two=()):
        """List the choices for a drop-down: empty, the two choices, then all known values."""
        values = sorted(v for v in inc[column].dropna().astype(str).unique())
        if proposed and proposed not in values:
            values.append(proposed)
        top = [c for c in two if c]  # the two choices first, when rule and model disagree
        return [""] + top + [v for v in values if v not in top]

    def field(label, column, key):
        """Show one TOPdesk drop-down with the helper's proposal and what the agent chose."""
        proposed = props.get(key, (None, "", ""))[0]
        two = r["choices"].get(key, [])
        opts = options(column, proposed, two)
        st.selectbox(
            label, opts, index=opts.index(proposed) if proposed in opts else 0, key=f"{key}_{wkey}"
        )
        if proposed:
            st.caption(f"Helper: {props[key][1]}  |  from: '{hide(props[key][2])[:70]}'")
        elif two and r["choices"].get("pairs"):
            said = "; ".join(
                f"{who}: {c or '-'} / {s or '-'}" for who, c, s in r["choices"]["pairs"]
            )
            st.caption(
                f"Helper: our rule and the model disagree, so nothing is filled in ({said}). Choose one pair."
            )
        elif len(two) == 1:
            st.caption(
                f"Helper: the model could not check this one, so it is not filled in. Please confirm: {two[0]}"
            )
        elif two:
            st.caption(
                "Helper: our rule and the model disagree, so nothing is filled in. Choose: "
                + " or ".join(two)
            )
        else:
            st.caption("Helper: no suggestion")
        if show_truth:
            actual = str(t[column]) if pd.notna(t[column]) else "(empty)"
            same = (
                ""
                if not proposed
                else (" - same" if str(proposed).lower() == actual.lower() else " - different")
            )
            st.caption(f"Agent chose: {actual}{same}")

    left, right = st.columns([1, 1.6], gap="large")
    with left:
        st.markdown("<div class='td-sec'>Details</div>", unsafe_allow_html=True)
        st.text_input(
            "Brief Description", hide(str(t["Brief Description (Details)"])), disabled=True
        )
        st.text_input("Entry", "E-mail", disabled=True)
        field("Call Type *", "Call Type", "Call Type")
        field("Category", "Category", "Category")
        field("Subcategory", "Subcategory", "Subcategory")
        st.text_input("External Number", "", key=f"ext_{wkey}")
        if show_truth and pd.notna(t["External Number"]):
            st.caption("Agent typed an External Number (the helper does not propose it yet)")

        st.markdown("<div class='td-sec'>Planning</div>", unsafe_allow_html=True)
        st.text_input(
            "Duration", "" if pd.isna(t["Duration"]) else str(t["Duration"]), disabled=True
        )
        st.text_input(
            "Target date",
            "" if pd.isna(t["Target date"]) else str(t["Target date"])[:16],
            disabled=True,
        )

        st.markdown("<div class='td-sec'>Processing</div>", unsafe_allow_html=True)
        field("Operator Group *", "Operator Group", "Operator Group")
        st.selectbox("Operator *", [""], key=f"op_{wkey}")
        st.caption("Helper: never proposes a person")
        sup_value = props.get("Supplier", (None,))[0] or ""
        st.text_input("Supplier", sup_value, key=f"sup_{wkey}")
        if sup and sup.get("supplier_name"):
            st.caption(
                f"Helper: {props['Supplier'][1]}  |  {sup['supplier_name']} ({sup['status']} in the supplier list)"
            )
        elif sup:
            st.caption(f"Helper: {sup['status']}")
        else:
            st.caption("Helper: no suggestion")
        if show_truth:
            chosen = t["Suppliers.SupplierID"] if pd.notna(t["Suppliers.SupplierID"]) else "(empty)"
            st.caption(f"Agent chose: {chosen}")
        st.text_input("Status", "Nieuw", disabled=True)
        st.button("Save (simulation: nothing is saved)", disabled=True)

    with right:
        body = htmllib.escape(hide(t["request"]))
        body = re.sub(r"^\s*\d{2}-\d{2}-\d{4} \d{1,2}:\d{2} .{1,80}?:[ \t]*\n", "", body)
        st.markdown(
            f"<div class='td-mail'><div class='td-meta'><b>{htmllib.escape(p['sender'])}</b>"
            f"<span>{t['created']:%B %d, %Y %I:%M %p}</span></div><pre>{body}</pre></div>",
            unsafe_allow_html=True,
        )
        notes = []
        chk = r["check"]
        if chk["template"]:
            missing = [c["field"] for c in chk["checks"] if not c["present"]]
            notes.append(
                f"Template {chk['template']}: "
                + (
                    "complete"
                    if not missing
                    else "missing " + ", ".join(missing) + " (advice; the agent decides)"
                )
            )
        elif r["kind"].get("unknown_type"):
            notes.append(f"Request type '{r['kind']['unknown_type']}' is not in CEVA's guidelines")
        else:
            notes.append(f"Kind of email: {r['kind']['kind']} (no template check)")
        if r["history"]:
            seen = sum(h["answered"] > 0 for h in r["history"])
            still = sum(bool(h["open_calls"]) for h in r["history"])
            notes.append(
                f"Products: {len(r['history'])} in this email, {seen} handled in the last {WINDOW_DAYS} days, "
                f"{still} in an open ticket"
            )
        for h in r["history"]:
            if h["open_calls"]:
                notes.append(
                    f"Product {h['position']} ({hide(h['code'])}) is already in an open ticket: {', '.join(h['open_calls'])}"
                )
            elif h["answered"]:
                notes.append(
                    f"Product {h['position']} ({hide(h['code'])}) answered on {h['last_date']:%d-%m-%Y} in "
                    f"{h['last_call']} ({h['last_closure']})"
                )
            else:
                notes.append(
                    f"Product {h['position']} ({hide(h['code'])}): no earlier ticket in the last {WINDOW_DAYS} days"
                )
        st.markdown(
            "<div class='td-help'><b>Helper</b><br>"
            + "<br>".join(htmllib.escape(n) for n in notes)
            + "</div>",
            unsafe_allow_html=True,
        )

        earlier = [h for h in r["history"] if h["answered"]]
        if earlier:
            st.markdown(
                "<div class='td-sec'>Earlier tickets for these products</div>",
                unsafe_allow_html=True,
            )
            for h in earlier[:5]:
                old = inc[inc["Call Number"] == h["last_call"]]
                if old.empty:
                    continue
                o = old.iloc[0]
                days = (t["created"] - h["last_date"]).days
                with st.expander(
                    f"Product {h['position']}: earlier ticket {h['last_call']}, closed as "
                    f"'{h['last_closure']}' on {h['last_date']:%d-%m-%Y} ({days} days before)"
                ):
                    st.markdown(
                        f"**{o['Call Number']}**  |  {o['Category']}  |  {o['Subcategory']}  |  "
                        f"closed as: **{o['Closure Code']}**  |  arrived {o['created']:%d-%m-%Y %H:%M}"
                    )
                    old_body = htmllib.escape(hide(o["request"]))
                    old_body = re.sub(
                        r"^\s*\d{2}-\d{2}-\d{4} \d{1,2}:\d{2} .{1,80}?:[ \t]*\n", "", old_body
                    )
                    st.markdown(
                        f"<div class='td-mail'><pre>{old_body}</pre></div>", unsafe_allow_html=True
                    )
            if len(earlier) > 5:
                st.caption(f"... and {len(earlier) - 5} more products with an earlier ticket")

        # ------------------------------------------------ step 7b: the first message to the warehouse colleague
        st.markdown(
            "<div class='td-sec'>Message to the warehouse colleague (draft, PROTOTYPE)</div>",
            unsafe_allow_html=True,
        )
        buttons = draft_buttons()  # (label, model) pairs: one button per local model
        st.caption(
            "Prototype: the team has not chosen the local model yet. "
            + (
                "Two models can be tried on the same email: "
                + " and ".join(label for label, _ in buttons)
                + ". "
                if len(buttons) > 1
                else ""
            )
            + (
                "Only one model sits in memory at a time, so the first draft after a switch is slower."
                if len(buttons) > 1 and one_model_at_a_time()
                else ""
            )
        )
        chosen_sub = (
            st.session_state.get(f"Subcategory_{wkey}") or props.get("Subcategory", (None,))[0]
        )
        draft_key = f"draft_{wkey}_{abs(hash(str(chosen_sub))) % 10**6}"
        ready = {tag: draft_ready(tag) for _label, tag in buttons} if not OLLAMA_NOTE else {}
        if OLLAMA_NOTE:
            st.info(f"The draft is off: {OLLAMA_NOTE}")
        elif not any(ready.values()):
            st.info(
                "Start the local AI model (Ollama, or vLLM when CEVA_DRAFT_BACKEND is vllm) to write the draft. "
                "Everything else on this page works without it. "
                "Models needed: " + ", ".join(f"{label} ({tag})" for label, tag in buttons) + "."
            )
        else:
            for column, (label, tag) in zip(st.columns(len(buttons)), buttons, strict=True):
                result_key = f"{draft_key}_{tag}"
                with column:
                    if st.button(
                        f"Write the draft with {label}",
                        key="btn_" + result_key,
                        disabled=not ready[tag],
                        help=None if ready[tag] else not_ready_help(label, tag),
                    ):
                        with st.spinner(f"{label} is writing the question..."):
                            try:  # the earlier agent examples are in folder 11 of the data folder
                                drafted = first_message(
                                    p["body"], chosen_sub, settings.get("zero_code"), model=tag
                                )
                            except Exception:  # no examples file here: write it without examples
                                try:
                                    drafted = first_message(
                                        p["body"],
                                        chosen_sub,
                                        settings.get("zero_code"),
                                        model=tag,
                                        examples=[],
                                    )
                                except Exception as error:  # this model only: the page goes on
                                    drafted = {
                                        "draft": None,
                                        "problems": [f"the draft failed ({type(error).__name__})"],
                                    }
                            st.session_state[result_key] = drafted
                            # the text box keeps what the agent typed under its key: drop it, so the
                            # new draft is shown and not the old edit
                            st.session_state.pop("text_" + result_key, None)
                    if not ready[tag]:
                        st.caption(not_ready_help(label, tag))
                    res = st.session_state.get(result_key)
                    if res and res["draft"]:
                        st.text_area(
                            f"Draft by {label} (the agent edits it if needed, then sends it)",
                            hide(res["draft"]),
                            height=280,
                            key="text_" + result_key,
                        )
                        st.caption(
                            f"{label} wrote only the question, with {res['examples']} real agent example(s) "
                            f"from the same subcategory, in {res['seconds']} s. The lines under it are copied "
                            "from the email. Safety check passed: no invented numbers or codes. Nothing is sent."
                        )
                    elif res:
                        st.warning(
                            f"No safe draft from {label} for this email ("
                            + "; ".join(res["problems"])
                            + "). The agent writes the message as today."
                        )
        if show_truth:
            real = real_first_messages().get(t["Call Number"])
            if real:
                with st.expander(
                    "What the agent really sent (first message to the warehouse colleague)"
                ):
                    st.text(hide(real))
    st.stop()

# ---------------------------------------------------------------- page 1: one email through steps 1 to 7
t = todays.iloc[st.session_state.i]
r = run(t, lookups, by_code, settings.get("zero_code"), suppliers, field_model)
if field_model and field_model.note:  # for example: Ollama not reachable, words model alone
    st.caption(f"Helper: {field_model.note}")
st.title(f"Ticket {t['Call Number']}")
st.caption(
    f"Email arrived {t['created']:%d-%m-%Y %H:%M}. History looked up only in tickets before this moment."
)

with st.expander("Step 1 - The email as it arrived", expanded=False):
    st.text(hide(t["request"]))

with st.expander("Step 2 - Clean email", expanded=True):
    p = r["parts"]
    st.markdown(f"**From:** {p['sender']}  |  **Sent:** {p['sent']}  |  **To:** {p['to']}")
    st.markdown(f"**Subject:** {hide(p['subject'])}")
    st.text(hide(p["body"]))

st.subheader("Step 3 - What kind of email")
k = r["kind"]
st.info(
    f"{k['kind']}"
    + (f"  |  template: {k['template']}" if k.get("template") else "")
    + (f"  |  unknown type: {k['unknown_type']}" if k.get("unknown_type") else "")
)

st.subheader("Step 4 - Proposed TOPdesk fields")
truth_col = {
    "Category": "Category",
    "Subcategory": "Subcategory",
    "Call Type": "Call Type",
    "Operator Group": "Operator Group",
    "Supplier": "Suppliers.SupplierID",
}
rows = []
for field in truth_col:
    value, source, evidence = r["proposals"].get(field, (None, "", ""))
    two = r["choices"].get(field, [])
    if not value and two:
        source = (
            "the model could not check this one: please confirm"
            if len(two) == 1
            else "our rule and the model disagree: the agent chooses"
        )
    row = {
        "Field": field,
        "Proposal": value if value else ("choose: " + " or ".join(two) if two else "no suggestion"),
        "Source": source,
        "Found in": hide(evidence),
    }
    if show_truth:
        actual = t[truth_col[field]]
        row["Agent chose"] = actual
        row["Same?"] = (
            "" if not value else ("yes" if str(value).lower() == str(actual).lower() else "no")
        )
    rows.append(row)
st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
if r["choices"].get("pairs"):
    st.info(
        "Our rule and the model disagree on the Category, so nothing is filled in. Choose one pair: "
        + " or ".join(f"{who}: {c or '-'} / {s or '-'}" for who, c, s in r["choices"]["pairs"])
    )
sup = r.get("supplier")
if sup:
    if sup["supplier_name"]:
        st.success(
            f"Supplier {sup['supplier_id']} = {sup['supplier_name']}  ({sup['status']} in the supplier list)"
        )
    else:
        st.warning(f"Supplier {sup['supplier_id']}: {sup['status']}")
if r["codes"]:
    st.write(
        "Products in the email (in order): "
        + ", ".join(f"{i}. {c}" for i, c in enumerate(r["codes"], 1))
    )

st.subheader("Step 5 - Template check (advice only, never refuses)")
chk = r["check"]
if chk["template"]:
    missing = [c["field"] for c in chk["checks"] if not c["present"]]
    if missing:
        st.warning(f"{chk['template']}: missing {', '.join(missing)}")
    else:
        st.success(f"{chk['template']}: all required fields present")
    st.dataframe(pd.DataFrame(chk["checks"]), hide_index=True)
else:
    st.write("No bol template recognised, so no template check.")

st.subheader(f"Step 6 - Product history (last {WINDOW_DAYS} days)")
if r["history"]:
    hist = pd.DataFrame(
        [
            {
                "#": h["position"],
                "Product": h["code"],
                f"Answered (last {WINDOW_DAYS} days)": h["answered"],
                "Last ticket": h["last_call"] or "",
                "Answered on": "" if h["last_date"] is None else f"{h['last_date']:%d-%m-%Y}",
                "Closed as": h["last_closure"] or "",
                "Still open in": ", ".join(h["open_calls"]),
            }
            for h in r["history"]
        ]
    )
    st.dataframe(hist, hide_index=True, width="stretch")
else:
    st.write("No product codes in this email.")

st.subheader("Step 7 - Agent card")
card = st.container(border=True)
for field, (value, source, _) in r["proposals"].items():
    extra = (
        f" = {sup['supplier_name']}"
        if field == "Supplier" and sup and sup.get("supplier_name")
        else ""
    )
    card.markdown(f"**{field}:** {value}{extra}  _( {source} )_")
if r["choices"].get("pairs"):
    card.markdown(
        "**Category / Subcategory:** choose one pair: "
        + " or ".join(f"{who}: {c or '-'} / {s or '-'}" for who, c, s in r["choices"]["pairs"])
    )
else:
    for field in ("Category", "Subcategory"):
        two = r["choices"].get(field, [])
        if two and field not in r["proposals"]:
            why = (
                "the model could not check it"
                if len(two) == 1
                else "our rule and the model disagree"
            )
            card.markdown(
                f"**{field}:** {'confirm' if len(two) == 1 else 'choose'} {' or '.join(two)}  _( {why} )_"
            )
if not r["proposals"] and not any(r["choices"].get(f) for f in ("Category", "Subcategory")):
    card.write("No field proposals for this email: the agent fills in the fields as today.")
for h in r["history"]:
    if h["open_calls"]:
        card.error(
            f"Product {h['position']} is already in an open ticket: {', '.join(h['open_calls'])}. Do not ask the warehouse twice."
        )
    elif h["answered"]:
        card.info(
            f"Product {h['position']} was answered on {h['last_date']:%d-%m-%Y} in {h['last_call']} ({h['last_closure']})."
        )
if chk["template"] and not chk["complete"]:
    card.warning(
        "Template incomplete: the agent decides whether to ask bol for the missing fields."
    )
card.caption(
    "A model proposes, an agent confirms. The helper never sends, refuses or writes into TOPdesk."
)

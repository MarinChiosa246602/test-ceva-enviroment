"""API ONLY: read tickets from TOPdesk, run the helper in memory, keep only labels and counts.

Used by the evaluation dashboard (source "Live from TOPdesk") and by the TOPdesk page when
CEVA_API_ONLY=1. "API only" means no local data is read:

  - the tickets come from the TOPdesk API only (GET requests, the nine fields of --no-id);
  - the rules come from the rules file (src/ceva_helper/core/rules/learned_rules.json, or
    CEVA_RULES_FILE), never from helper_store.sqlite in the data folder;
  - no field models (their file sits in the data folder), no draft (its examples come from the
    data folder), no supplier list (a local file), no product history.

Nothing is written to disk. labels_frame() keeps only the saved and proposed Category and
Subcategory per ticket: no ticket number, no text.
"""

import sys

sys.dont_write_bytecode = True  # no __pycache__ files for the modules imported below

import os  # noqa: E402  (the line above must come first)
import types  # noqa: E402

import pandas as pd  # noqa: E402

# readonly_test sets the text mode before it imports the pipeline, so take the pipeline from it
from ceva_helper.topdesk import readonly_test as td  # noqa: E402

pipeline = td.pipeline
FIELDS = td.FIELDS[1:]  # the nine fields of --no-id: never 'id', never the caller
MAX_TICKETS = 500
PAGE_SIZE = 25  # tickets per request: small pages answer well within the time limit
LEVELS = {"category": "Category", "subcategory": "Subcategory"}


def load_rules_only():
    """The rules from the rules file only, never from the helper store in the data folder.

    Returns:
        (lookups, zero_code, settings), as readonly_test.load_store() returns them.
    """
    lookups, settings = td.read_rules_file(td.rules_file())
    return lookups, settings.get("zero_code"), settings


def login_parts(user, token):
    """The login name and token without the spaces or line end a paste can add (as the CLI does).

    Raises:
        readonly_test.StopError: one of them is empty, so nothing is sent to TOPdesk.
    """
    user, token = (user or "").strip(), (token or "").strip()
    if not user or not token:
        raise td.StopError(
            4, "The login name and the token must not be empty. Nothing was sent to TOPdesk."
        )
    return user, token


def read_tickets(base, user, token, *, text_mode, date_from=None, date_to=None, use_fake=False):
    """Read the tickets (GET only) from the API, or from the made-up fake TOPdesk.

    Args:
        base: the API address, https://<host>/tas/api (ignored with use_fake).
        user: the login name of the API account (ignored with use_fake).
        token: its application token, kept in memory only (ignored with use_fake).
        text_mode: 'live' for text as TOPdesk holds it, 'export' for text like the export.
        date_from: first creation date (YYYY-MM-DD, UTC day); empty = 30 days before date_to.
        date_to: last creation date (YYYY-MM-DD, UTC day); empty = today.
        use_fake: read the made-up fake TOPdesk instead (rehearsal).

    Returns:
        (tickets, calls, lookups, zero_code, settings): the raw tickets, the number of GET
        requests and the rules from the rules file (never from the data folder).

    Raises:
        readonly_test.StopError: login, permission, date or TOPdesk problem (message is safe).
    """
    pipeline.TEXT_MODE = text_mode  # the switch, for every helper function in this process
    os.environ["CEVA_TEXT_MODE"] = text_mode
    lookups, zero_code, settings = load_rules_only()
    fake = None
    try:
        if use_fake:
            from ceva_helper.topdesk.fake_server import FakeTopdesk

            fake = FakeTopdesk(text_mode, lookups).start()
            reader = td.Reader(fake.base_url, fake.user, fake.token)
            ns = types.SimpleNamespace(dry_run=True, date_from=None, date_to=None)
        else:
            user, token = login_parts(user, token)
            reader = td.Reader((base or "").strip(), user, token)
            ns = types.SimpleNamespace(
                dry_run=False, date_from=date_from or None, date_to=date_to or None
            )
        start_iso, end_iso, _, _ = td.date_window(ns)
        td.login_check(reader)
        tickets, _info = td.list_tickets(
            reader, start_iso, end_iso, PAGE_SIZE, MAX_TICKETS, False, FIELDS
        )
        calls = reader.calls
    finally:
        if fake is not None:
            fake.stop()
    return tickets, calls, lookups, zero_code, settings


def read_and_run(base, user, token, *, text_mode, date_from=None, date_to=None, use_fake=False):
    """Read the tickets (GET only) and run the rules on each, in memory.

    The arguments are those of read_tickets.

    Returns:
        (cards, calls): one dict per ticket (inc, result, error) and the number of GET requests.

    Raises:
        readonly_test.StopError: login, permission, date or TOPdesk problem (message is safe).
    """
    tickets, calls, lookups, zero_code, _settings = read_tickets(
        base,
        user,
        token,
        text_mode=text_mode,
        date_from=date_from,
        date_to=date_to,
        use_fake=use_fake,
    )
    cards = []
    for inc in tickets:
        card = {"inc": inc, "result": None, "error": None}
        try:
            ticket, _notes = td.to_ticket(inc)
            card["result"] = pipeline.run(ticket, lookups, {}, zero_code)
        except Exception as error:  # never keep the message: it could hold ticket text
            card["error"] = type(error).__name__
        cards.append(card)
    return cards, calls


def labels_frame(cards):
    """Saved and proposed Category and Subcategory per ticket: labels only, no number, no text.

    Columns truth_category, truth_subcategory (saved in TOPdesk), pred_category, pred_subcategory
    (proposed by the helper), NA where empty; the same columns as the evaluation runner's
    'generic' format. A proposal is spelled as TOPdesk spells the same label when they differ only
    in case or spaces, so a right proposal always equals the saved name.
    """
    rows = []
    for card in cards:
        inc, result = card["inc"], card["result"]
        proposals = {} if result is None else result["proposals"]
        row = {}
        for level, field in LEVELS.items():
            saved = " ".join(td.name_of(inc.get(td.COMPARE[field])).split())
            prop = proposals.get(field)
            row[f"truth_{level}"] = saved or None
            row[f"pred_{level}"] = None if prop is None else " ".join(str(prop[0]).split())
        rows.append(row)
    frame = pd.DataFrame(rows, columns=[f"{k}_{lv}" for k in ("truth", "pred") for lv in LEVELS])
    for level in LEVELS:
        saved_names = frame[f"truth_{level}"].dropna()
        spelling = {name.casefold(): name for name in saved_names}
        frame[f"pred_{level}"] = frame[f"pred_{level}"].map(
            lambda v, s=spelling: s.get(v.casefold(), v), na_action="ignore"
        )
    return frame.astype("string")


def field_counts(cards):
    """Per field of the five: tickets, proposed, right, wrong, empty, no saved (counts only)."""
    rows = [td.compare(c["result"], c["inc"]) for c in cards if c["result"] is not None]
    table = td.tally(rows)
    errors = sum(1 for c in cards if c["error"])
    return [
        {
            "field": field,
            "tickets": len(cards),
            "proposed": t["proposed"],
            "saved in TOPdesk": t["tickets"] - t["no saved"],
            "right": t["right"],
            "wrong": t["wrong"],
            "empty": t["empty"],
            "helper errors": errors,
        }
        for field, t in table.items()
    ]

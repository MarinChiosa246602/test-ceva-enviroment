"""Read-only test of the helper on a TOPdesk test environment. Counts only, nothing saved.

Run it in the code folder (the one with pyproject.toml), in a plain terminal:

    uv run ceva-topdesk-test --dry-run
    uv run ceva-topdesk-test --base-url https://<host>/tas/api

BEFORE YOU START
  The test needs our learned rules. When the data folder (CEVA_DATA_DIR, default: 'data'
  in the code folder) holds '10 Simulated TOPdesk (Plan B)', it reads them from
  helper_store.sqlite there. Without it, it reads the rules file
  src/ceva_helper/core/rules/learned_rules.json, so no data folder is needed. To set a data folder, in
  PowerShell:
      $env:CEVA_DATA_DIR='<data folder that holds folder 10>'
  Both files are opened read-only. Use PowerShell or Windows Terminal (not Git Bash, not a
  notebook, not the run window of an editor): only there the token can be typed hidden.

WHAT IT DOES, STEP BY STEP
  1. Our rules data. Reads the lookup tables of the helper (Type line -> Category and
     Subcategory, site -> Operator Group) from our own store in folder 10
     (helper_store.sqlite), or from the rules file when there is no store. Both are opened
     read-only. CEVA's warehouse list (lists/warehouses.py) comes first for the Operator
     Group. The product history is left EMPTY, so no ticket of the export can mix into
     the test.
  2. Login check. Asks for the login name and the application token (the token is not shown),
     then reads the list of call types. That list holds labels only, no ticket.
  3. Label check (only with --labels). Reads TOPdesk's lists of categories, subcategories,
     call types and operator groups and counts how many of our labels are in them.
     The supplier list is never read.
  4. Ticket list. Reads the tickets created in the date range, page by page. It asks for ten
     fields only: id, number, briefDescription, request, creationDate, category, subcategory,
     callType, operatorGroup, supplier. It never asks for the caller. If TOPdesk sends any
     other field anyway, the run stops after that first page. 'id' is TOPdesk's internal
     ticket id; it is used only to avoid counting a ticket twice. With --no-id it is not
     asked (nine fields) and the ticket number does that job.
  5. Shape check. Counts what the request text looks like (header line, subject line, Type
     line, HTML, Windows line ends, several emails in one text, ITEM codes, PERSON tokens,
     13-digit numbers, bol SKUs, ...), as yes / no counts, and advises which --text-mode fits.
  6. The helper. Each text is cleaned up in memory (HTML to plain text, Windows line ends,
     the oldest email when the text holds several, a subject line from the short description
     when the text has none, ** stars around labels removed, the creation date to Dutch
     time). Then the helper runs: the fixed
     rules only, unless --field-models is given. The draft message is never made.
  7. The counts. For each of the five fields the proposal is compared with the value saved on
     the ticket: right, wrong, empty (nothing proposed) or no saved value. One table of counts
     is printed, plus the kinds of email and the errors by type.

WHAT IT NEVER DOES
  - It never changes anything in TOPdesk. All calls go through one function, get(), which only
    sends read requests (GET). There is no code for any other kind of request.
  - It never asks for the caller's name or contact details, and never opens a single ticket,
    its requests, its actions or its attachments. Only the list call with the ten fields.
  - It writes no data file: no log, no table file, no cache. Everything is in memory and is
    gone when the program ends. Python itself may save compiled copies of the helper's own
    code (code only, in the __pycache__ folders of src/ceva_helper) the first time it runs.
    With PYTHONDONTWRITEBYTECODE=1 set in the window it saves none.
  - It prints no ticket text, no ticket number, no name, no product code and no supplier
    number. Only counts, percentages and fixed words.
  - It never shows or keeps the token. It is typed at the start and lives in memory only.
  - It never contacts another host than the one given with --base-url (redirects are refused).
    With --field-models the meaning model is asked through Ollama on this laptop only.

EXIT CODES
  0 = finished, 2 = login or permission problem, 3 = other problem with TOPdesk or the run,
  4 = local set-up problem (store not found, wrong option), 130 = stopped with Ctrl+C.

RULES FOR THE REAL TEST
  Run it in a plain terminal. Do not send the output to a file (no '>' and no Tee-Object), do
  not run it in a notebook, and do not paste the token anywhere. Note the counts by hand.
  With --field-models: Ollama must run on this laptop and OLLAMA_DEBUG must not be set.
"""

import sys

sys.dont_write_bytecode = True  # no __pycache__ files for the modules imported below

import argparse  # noqa: E402  (the line above must come first)
import base64  # noqa: E402
import getpass  # noqa: E402
import html  # noqa: E402
import json  # noqa: E402
import math  # noqa: E402
import os  # noqa: E402
import re  # noqa: E402
import sqlite3  # noqa: E402
import time  # noqa: E402
import traceback  # noqa: E402
import urllib.error  # noqa: E402
import urllib.parse  # noqa: E402
import urllib.request  # noqa: E402
import warnings  # noqa: E402
from collections import Counter  # noqa: E402
from datetime import UTC, date, datetime, timedelta  # noqa: E402
from pathlib import Path  # noqa: E402

# The text mode is chosen with --text-mode. A value left in the environment is not used.
os.environ["CEVA_TEXT_MODE"] = "export"

import pandas as pd  # noqa: E402

from ceva_helper.core import pipeline  # noqa: E402  (our engine, after the text mode is set)
from ceva_helper.core.settings import OLLAMA_URL, RULES_FILE, SIM_DIR  # noqa: E402
from ceva_helper.lists.supplier_names import load_supplier_names  # noqa: E402

# The only fields ever asked from TOPdesk. The caller is not in this list, on purpose.
FIELDS = (
    "id",
    "number",
    "briefDescription",
    "request",
    "creationDate",
    "category",
    "subcategory",
    "callType",
    "operatorGroup",
    "supplier",
)
# TOPdesk sends a linked field (one that holds {id, name}) in the ticket list only when it is asked
# as '<field>.name'. Asked as plain 'category' it is silently left out, so every saved Category,
# Subcategory, Call Type, Operator Group and Supplier looked missing. The answer still has the plain
# key ('category': {'name': ...}), so everything after the request uses the plain names.
LINKED = ("category", "subcategory", "callType", "operatorGroup", "supplier")


def asked_names(fields):
    """The names to put in the 'fields' parameter: linked fields as '<field>.name'."""
    return [f"{field}.name" if field in LINKED else field for field in fields]


# Our field name -> the name of the saved field in TOPdesk.
COMPARE = {
    "Category": "category",
    "Subcategory": "subcategory",
    "Call Type": "callType",
    "Operator Group": "operatorGroup",
    "Supplier": "supplier",
}
LOCAL_HOSTS = ("127.0.0.1", "localhost", "::1")
LEARN_START = pd.Timestamp("2025-02-04")  # the rules and models learned from this day on
TIMEOUT = 120  # seconds to wait for one answer (a page of tickets with linked fields is slow)
PAUSE = 0.2  # seconds between two pages, to be gentle on the server
USER_AGENT = "ceva-ssa-readonly-check/1.0"

STEP = "start"  # the step that is running, for the message when something goes wrong

HELP_END = """\
BEFORE YOU START
  The test needs our learned rules: helper_store.sqlite in '10 Simulated TOPdesk (Plan B)'
  when the data folder (CEVA_DATA_DIR, default: 'data' in the code folder) holds it, else the
  rules file src/ceva_helper/core/rules/learned_rules.json (no data folder needed). To set a
  data folder:
      $env:CEVA_DATA_DIR='<data folder that holds folder 10>'
  Both files are opened read-only. Use PowerShell or Windows Terminal (not Git Bash, not a
  notebook, not the run window of an editor): only there the token can be typed hidden.
  So that Python saves no compiled copy of the code either, first set in the same window:
      $env:PYTHONDONTWRITEBYTECODE='1'

THE ORDER ON THE TEST DAY
  1. Practise:      --dry-run
  2. First look:    --base-url https://<host>/tas/api --shape-only --labels
                    Read 'Tickets read' and the line 'Advice: --text-mode ...'.
  3. The test:      --base-url https://<host>/tas/api --text-mode <the advice>
  When 0 tickets are read, widen the dates: --from 2026-10-01 --to 2026-11-12.
  For a careful first try, add --max-tickets 5.

RULES FOR THE REAL TEST
  Do not send the output to a file (no '>' and no Tee-Object). Do not run it in a notebook.
  Do not paste the token anywhere. Take no screenshot. Note the counts by hand.
  --field-models only with CEVA's agreement; then Ollama must run on this laptop and
  OLLAMA_DEBUG must not be set.

EXIT CODES
  0 finished, 2 login or permission problem, 3 other problem with TOPdesk or the run,
  4 local set-up problem or wrong option, 130 stopped with Ctrl+C.
"""


class StopError(Exception):
    """Stops the run with an exit code and a fixed sentence (never ticket text)."""

    def __init__(self, code, message):
        """Keep the exit code and the sentence."""
        super().__init__(message)
        self.code = code
        self.message = message


def say(text=""):
    """Print one line on the screen (the only output of this program)."""
    print(text, flush=True)


def step(title):
    """Print a step title and remember the step."""
    global STEP
    STEP = title
    say()
    say(f"--- {title}")


# ---------------------------------------------------------------- talking to TOPdesk: read only
class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Refuse every redirect, so the login can never be sent to another address."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        """Return None: urllib then reports the 3xx status as an error."""
        return None


def check_base_url(url):
    """Check the address of the API and return it without a trailing slash."""
    try:
        parts = urllib.parse.urlsplit(url.strip())
        host = parts.hostname or ""
        _ = parts.port  # raises ValueError when the port is not a number
    except ValueError:
        raise StopError(4, "--base-url must look like https://<host>/tas/api") from None
    if parts.scheme not in ("https", "http") or not host:
        raise StopError(4, "--base-url must look like https://<host>/tas/api")
    if parts.scheme == "http" and host not in LOCAL_HOSTS:
        raise StopError(4, "--base-url must start with https:// (plain http only for 127.0.0.1)")
    if parts.username or parts.password or parts.query or parts.fragment:
        raise StopError(4, "--base-url must hold only the address: no login, no '?' and no '#'")
    return urllib.parse.urlunsplit((parts.scheme, parts.netloc, parts.path.rstrip("/"), "", ""))


class Reader:
    """Sends read requests to one TOPdesk address. It has no way to send anything else."""

    def __init__(self, base_url, user, token):
        """Keep the address and build the login header (HTTP Basic: login name and token)."""
        self.base = check_base_url(base_url)
        self.local = (urllib.parse.urlsplit(self.base).hostname or "") in LOCAL_HOSTS
        self._auth = "Basic " + base64.b64encode(f"{user}:{token}".encode()).decode()
        handlers = [_NoRedirect()]
        if self.local:
            handlers.append(urllib.request.ProxyHandler({}))  # never a proxy for this laptop
        self._opener = urllib.request.build_opener(*handlers)
        self.calls = 0

    def get(self, path, params=None):
        """The ONLY function that talks to TOPdesk. Returns (status, data or None).

        It sends a read request (GET) and nothing else. An error status (400, 401, 403, ...)
        is returned as a number; the body of an error answer is never read or shown.
        """
        url = self.base + path
        if params:
            url += "?" + urllib.parse.urlencode(params)
        req = urllib.request.Request(  # noqa: S310  (the scheme is checked in check_base_url)
            url,
            method="GET",
            headers={
                "Authorization": self._auth,
                "Accept": "application/json",
                "User-Agent": USER_AGENT,
            },
        )
        for attempt in (1, 2):
            self.calls += 1
            try:
                with self._opener.open(req, timeout=TIMEOUT) as resp:
                    status, body = resp.status, resp.read()
                break
            except urllib.error.HTTPError as error:
                error.close()
                return error.code, None
            except (urllib.error.URLError, OSError) as error:
                reason = getattr(error, "reason", error)
                if attempt == 1 and isinstance(reason, TimeoutError):
                    continue  # a read can be asked again: TOPdesk was only slow
                raise StopError(
                    3,
                    "No connection to TOPdesk: the address could not be reached, the answer took "
                    f"too long, or the certificate was refused ({type(reason).__name__}). "
                    "Check --base-url and the network.",
                ) from None
        if not body:
            return status, None
        try:
            return status, json.loads(body)
        except ValueError:
            raise StopError(
                3,
                "The address answered, but not with data in the JSON format. "
                "Check that --base-url ends with /tas/api.",
            ) from None


def refuse(status, what):
    """Turn an error status into a StopError with plain advice."""
    if status == 401:
        return StopError(
            2,
            f"Login refused (401) while reading {what}. The login name or the application token "
            "is wrong, or the token has expired. Use the application token of the API account, "
            "not the password of the web page. Type the token again with care: one wrong or "
            "missing character is enough.",
        )
    if status == 403:
        return StopError(
            2,
            f"No permission (403) while reading {what}. The API account needs read "
            "permission on first line incidents and the permission to use the REST API.",
        )
    if status == 400:
        return StopError(3, f"TOPdesk refused the question (400) while reading {what}.")
    if status == 404:
        return StopError(
            3, f"Not found (404) while reading {what}. Check that --base-url ends with /tas/api."
        )
    return StopError(3, f"TOPdesk answered with status {status} while reading {what}.")


def login_check(reader):
    """Step 2: read the call types (labels only). Stops the run when the login does not work."""
    status, data = reader.get("/incidents/call_types")
    if status != 200 or not isinstance(data, list):
        raise refuse(status, "the call types")
    say(f"Login works: yes. Call types readable: {len(data)} names.")


def list_tickets(
    reader, start_iso, end_iso, page_size, max_tickets, drop_extra=False, fields=FIELDS
):
    """Step 4: read the tickets created in [start, end), page by page. Returns (tickets, info).

    Only the fields in `fields` are asked (the ten FIELDS, or nine without 'id'). Every answer
    is cut down to those fields at once. If TOPdesk sends a field that was not asked, no next
    page is asked and the run stops (or, with drop_extra, goes on without it; a caller field
    always stops the run). Never more tickets are asked than max_tickets still allows.
    """
    query = f"creationDate=ge={start_iso};creationDate=lt={end_iso}"
    tickets, seen = [], set()
    info = Counter()
    extra_names = set()
    page_start = 0
    max_pages = math.ceil(max_tickets / page_size) + 2
    while len(tickets) < max_tickets and info["pages"] < max_pages:
        status, data = reader.get(
            "/incidents",
            {
                "query": query,
                "fields": ",".join(asked_names(fields)),
                "pageStart": page_start,
                "pageSize": min(page_size, max_tickets - len(tickets)),
                "sort": "creationDate:asc,id:asc",
                "dateFormat": "iso8601",
            },
        )
        if status not in (200, 204, 206):
            raise refuse(status, "the ticket list")
        info["pages"] += 1
        if status != 204 and not isinstance(data, list):
            raise StopError(
                3,
                "TOPdesk answered, but the ticket list is not a list. "
                "Check that --base-url ends with /tas/api.",
            )
        items = data if isinstance(data, list) else []
        for item in items:
            if not isinstance(item, dict):
                info["not a ticket"] += 1
                continue
            extra = set(item) - set(fields)
            if extra:
                info["tickets with extra fields"] += 1
                extra_names |= extra
            item = {k: item[k] for k in fields if k in item}  # the rest is dropped at once
            key = item.get("id") or item.get("number")
            if key is None or isinstance(key, (dict, list)):
                info["not a ticket"] += 1  # neither an id nor a ticket number
                continue
            if key in seen:
                info["read twice"] += 1
                continue
            seen.add(key)
            if len(tickets) < max_tickets:
                tickets.append(item)
            else:
                info["over the limit"] += 1
        if extra_names and (
            not drop_extra or any(str(n).lower().startswith("caller") for n in extra_names)
        ):
            break  # do not ask for another page: the stop below follows at once
        if status != 206 or not items:
            break
        page_start += len(items)
        if not reader.local:
            time.sleep(PAUSE)
    else:
        if len(tickets) >= max_tickets:
            info["stopped at the limit"] = 1
        else:
            info["stopped at the page cap"] = 1
    if extra_names:
        names = sorted(
            n if re.fullmatch(r"[A-Za-z_]{1,40}", str(n)) else "(other)" for n in extra_names
        )
        caller = any(str(n).lower().startswith("caller") for n in extra_names)
        say(
            f"TOPdesk sent fields that were not asked, on {info['tickets with extra fields']} "
            f"tickets: {', '.join(dict.fromkeys(names))}. They were dropped at once."
        )
        if caller or not drop_extra:
            raise StopError(
                3,
                "The run stops here, because we promised to read only the agreed fields. No "
                "next page was asked, and nothing was kept or shown. Tell your TOPdesk admin; with --drop-extra-fields the run goes on without "
                "the extra fields (never when a caller field is among them).",
            )
    return tickets, info


# ---------------------------------------------------------------- our own store, read only
# RULES_FILE (from settings): the packaged rules file, src/ceva_helper/core/rules/learned_rules.json


def rules_file():
    """The rules file (made by ceva-export-rules): CEVA_RULES_FILE, else the packaged file."""
    env = (os.environ.get("CEVA_RULES_FILE") or "").strip()
    return Path(env) if env else RULES_FILE


def read_rules_file(path):
    """The three lookup tables and the settings from the rules file. Returns (lookups, settings)."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        lookups = {name: dict(data[name]) for name in ("category", "subcategory", "site")}
        settings = dict(data.get("settings") or {})
    except (OSError, ValueError, KeyError, TypeError):
        raise StopError(4, f"The rules file could not be read: {Path(path).name}.") from None
    return lookups, settings


def load_store(sim_dir=None):
    """Step 1: the lookup tables from helper_store.sqlite, opened read-only.

    Returns (lookups, zero_code, settings). lookups has the three keys the helper needs:
    category and subcategory (Type line -> label) and site (site -> Operator Group label).
    """
    path = Path(sim_dir or SIM_DIR) / "helper_store.sqlite"
    if not path.exists():
        rules = rules_file()
        if not rules.exists():
            raise StopError(
                4,
                f"No rules found. Either set CEVA_DATA_DIR to the data folder that holds "
                f"'10 Simulated TOPdesk (Plan B)' (helper store not found: {path}), or put the "
                f"rules file at {rules} (made with ceva-export-rules), or set CEVA_RULES_FILE.",
            )
        lookups, settings = read_rules_file(rules)
        say(f"Rules read from the rules file {rules.name} (no data folder needed).")
    else:
        db = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)
        try:
            lookups = {}
            for name in ("category", "subcategory", "site"):
                cur = db.execute(f"SELECT * FROM lookup_{name}")  # noqa: S608  (fixed names)
                cols = [c[0] for c in cur.description]
                value = cols.index("value")
                lookups[name] = {row[0]: row[value] for row in cur.fetchall()}
            cur = db.execute("SELECT * FROM settings")
            settings = dict(zip([c[0] for c in cur.description], cur.fetchone(), strict=True))
        except (sqlite3.Error, ValueError, TypeError):
            raise StopError(
                4, "The helper store could not be read. Build it again from the export."
            ) from None
        finally:
            db.close()
    say(
        f"Lookup tables read (read-only): Type line -> Category {len(lookups['category'])} rows, "
        f"Type line -> Subcategory {len(lookups['subcategory'])} rows, "
        f"site -> Operator Group {len(lookups['site'])} rows."
    )
    if not lookups["category"] and not lookups["site"]:
        raise StopError(4, "The lookup tables are empty, so the rules cannot propose anything.")
    for name in ("category", "subcategory", "site"):
        if not lookups[name]:
            say(f"Note: the {name} table is empty, so that rule will propose nothing.")
    say("Product history: empty on purpose (no ticket of the export is used).")
    return lookups, settings.get("zero_code"), settings


# ---------------------------------------------------------------- cleaning one request text
LOOKS_HTML = re.compile(
    r"(?i)<\s*/?\s*(html|body|div|p|br|table|tr|td|th|span|ul|ol|li|font|b|strong|a)"
    r"(\s[^<>]*)?/?\s*>"
)  # a real tag only: '<a.name@host>' in a plain email is an address, not a tag
ENTRY_HEAD = re.compile(r"(?m)^[ \t]*(\d{2}-\d{2}-\d{4} \d{1,2}:\d{2}) .{1,80}?:[ \t]*$")
SUBJECT_LINE = re.compile(r"(?im)^\s*(onderwerp|subject)\s*:")


def html_to_text(text):
    """Turn HTML into plain lines: line breaks for br, p, div, table rows; cells side by side."""
    text = re.sub(r"(?is)<(script|style)\b.*?</\1\s*>", "", text)
    text = re.sub(r"(?i)</t[dh]\s*>\s*<t[dh]\b[^>]*>", " ", text)
    text = re.sub(r"(?i)<br\s*/?>|</(p|div|tr|li|h[1-6]|table)\s*>", "\n", text)
    text = re.sub(r"(?s)<!--.*?-->|<[!?][^<>]*>", "", text)  # comments and the doctype line
    text = re.sub(r"</?[A-Za-z][^<>]*>", "", text)  # tags only; a loose '<' or '>' stays
    text = html.unescape(text).replace("\xa0", " ")
    lines = [line.strip() for line in text.split("\n")]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def pick_entry(text, which="oldest"):
    """When the text holds several emails, keep one. Returns (text, number of header lines).

    An email starts at a header line: 'DD-MM-YYYY H:MM name:'. The oldest one is the email that
    made the ticket, so that is the default. The dates in the header lines decide, not the order.
    """
    heads = list(ENTRY_HEAD.finditer(text))
    if len(heads) < 2 or which == "whole":
        return text, len(heads)
    blocks = []
    for n, head in enumerate(heads):
        end = heads[n + 1].start() if n + 1 < len(heads) else len(text)
        when = pd.to_datetime(head.group(1), format="%d-%m-%Y %H:%M", errors="coerce")
        if not pd.isna(when):
            blocks.append((when, n, text[head.start() : end]))
    if not blocks:
        return text, len(heads)
    chosen = min(blocks) if which == "oldest" else max(blocks)
    return chosen[2], len(heads)


def add_subject(text, brief):
    """Put 'Onderwerp: <short description>' in front when the text has no subject line."""
    brief = " ".join(brief.split()) if isinstance(brief, str) else ""
    if not brief:
        return text, False
    head = pipeline.HEADER.match(text)
    top, rest = (text[: head.end()], text[head.end() :]) if head else ("", text)
    if SUBJECT_LINE.search("\n".join(rest.split("\n")[:8])):
        return text, False
    return f"{top}Onderwerp: {brief}\n{rest}", True


def normalise(request, brief=None, entry="oldest"):
    """Make the text of one ticket look like the text the helper was built on.

    Returns (text, notes); notes says what was done. Nothing is printed or kept here.
    """
    notes = set()
    if not isinstance(request, str):
        request = ""
        notes.add("no text")
    text = request
    if "\r" in text:
        text = text.replace("\r\n", "\n").replace("\r", "\n")
        notes.add("line ends")
    if LOOKS_HTML.search(text):
        text = html_to_text(text)
        notes.add("html")
    if STAR_LABEL.search(text):  # '**Type verzoek:** value' -> 'Type verzoek: value'
        text = text.replace("**", "")
        notes.add("stars removed")
    text, heads = pick_entry(text.lstrip(), entry)
    if heads > 1:
        notes.add("several emails")
    text, added = add_subject(text, brief)
    if added:
        notes.add("subject added")
    return text, notes


def to_timestamp(value):
    """A creation date from TOPdesk as Dutch local time without a time zone (NaT when unreadable)."""
    try:
        stamp = pd.Timestamp(value) if isinstance(value, str) and value.strip() else pd.NaT
    except (ValueError, TypeError):
        return pd.NaT
    if stamp is not pd.NaT and stamp.tzinfo is not None:
        stamp = stamp.tz_convert("Europe/Amsterdam").tz_localize(None)
    return stamp


def to_ticket(inc, entry="oldest"):
    """One TOPdesk ticket -> the dict pipeline.run() needs (three keys), plus the notes."""
    text, notes = normalise(inc.get("request"), inc.get("briefDescription"), entry)
    created = to_timestamp(inc.get("creationDate"))
    if created is pd.NaT:
        notes.add("date not readable")
    return {"Call Number": inc.get("number"), "request": text, "created": created}, notes


# ---------------------------------------------------------------- comparing with the saved value
def norm(value):
    """Lower case, spaces at the ends removed, inner spaces collapsed. Nothing more."""
    return " ".join(str(value).split()).lower()


def name_of(value):
    """The name of a linked field ({id, name}); empty for null, missing or an empty name."""
    if isinstance(value, dict):
        name = value.get("name")
        return name if isinstance(name, str) else ""
    return ""


def saved_shape(inc, key):
    """How a saved field looks: filled, null, missing, empty name or other."""
    if key not in inc:
        return "missing"
    if inc[key] is None:
        return "null"
    if isinstance(inc[key], dict):
        return "filled" if name_of(inc[key]).strip() else "empty name"
    return "other"


SUPPLIER_NUMBER = re.compile(r"(?i)\d{3,8}(-r)?")


def compare(result, inc, names=None):
    """Compare the helper's result with the saved values of one ticket. Returns one small dict.

    Per field one outcome: 'right', 'wrong', 'empty' (nothing proposed), 'choices' (rule and
    model disagree, the agent gets two values) or 'no saved' (the ticket has no saved value).
    """
    row = {
        "out": {},
        "proposed": {},
        "among": {},
        "value": {},
        "number in name": False,
        "supplier in list": None,
    }
    choices = result.get("choices") or {}
    for field, api in COMPARE.items():
        saved = norm(name_of(inc.get(api)))
        prop = result["proposals"].get(field)
        ours = None if prop is None else norm(prop[0])
        if field == "Supplier" and prop is not None and names is not None:
            # CEVA's list turns our number into the name TOPdesk uses for that supplier
            mapped = names.name_for(prop[0])
            row["supplier in list"] = mapped is not None
            if mapped:
                ours = norm(mapped)
        row["proposed"][field] = ours is not None
        row["value"][field] = ours
        if not saved:
            row["out"][field] = "no saved"
        elif field in choices:
            row["out"][field] = "choices"
            row["among"][field] = saved in [norm(c) for c in choices[field] if c is not None]
        elif ours is None:
            row["out"][field] = "empty"
        elif ours == saved:
            row["out"][field] = "right"
        else:
            row["out"][field] = "wrong"
            digits = ours.removesuffix("-r")
            if field == "Supplier" and re.search(rf"(?<!\d){re.escape(digits)}(?!\d)", saved):
                row["number in name"] = True
    return row


def tally(rows):
    """Add the outcomes of all tickets up, per field."""
    out = {}
    for field in COMPARE:
        c = Counter(r["out"][field] for r in rows)
        out[field] = {
            "tickets": len(rows),
            "proposed": sum(r["proposed"][field] for r in rows),
            "right": c["right"],
            "wrong": c["wrong"],
            "empty": c["empty"],
            "choices": c["choices"],
            "among": sum(bool(r["among"].get(field)) for r in rows),
            "no saved": c["no saved"],
        }
    return out


def pct(part, whole):
    """A percentage with one decimal, or n/a when there is nothing to divide by."""
    return f"{100 * part / whole:.1f}" if whole else "n/a"


def print_table(title, rows, with_choices=False, supplier_ok=True):
    """Print the counts table of one run: one line per field, numbers only."""
    say()
    say(title)
    if not rows:
        say("  no tickets")
        return
    t = tally(rows)
    heads = ["field", "tickets", "proposed", "right", "wrong", "empty"]
    heads += ["2 choices"] if with_choices else []
    heads += ["no saved", "right when", "right of"]
    second = (
        ["", "", "", "", "", ""] + ([""] if with_choices else []) + ["value", "proposed %", "all %"]
    )
    lines = [heads, second]
    for field, c in t.items():
        scored = c["tickets"] - c["no saved"]
        scorable = supplier_ok or field != "Supplier"
        line = [field, c["tickets"], c["proposed"], c["right"], c["wrong"], c["empty"]]
        line += [c["choices"]] if with_choices else []
        line += [
            c["no saved"],
            pct(c["right"], c["right"] + c["wrong"]) if scorable else "n/a",
            pct(c["right"], scored) if scorable else "n/a",
        ]
        lines.append([str(x) for x in line])
    widths = [max(len(line[i]) for line in lines) for i in range(len(heads))]
    for n, line in enumerate(lines):
        say(
            "  "
            + "  ".join(
                x.ljust(w) if i == 0 else x.rjust(w)
                for i, (x, w) in enumerate(zip(line, widths, strict=True))
            )
        )
        if n == 1:
            say("  " + "  ".join("-" * w for w in widths))
    if with_choices:
        parts = [
            f"{field} {c['among']} of {c['choices']}" for field, c in t.items() if c["choices"]
        ]
        say(
            "  Two choices, saved value among them: "
            + (", ".join(parts) or "no two-choice tickets")
        )


def explain_table():
    """Print how to read the counts table."""
    say()
    say("How to read the table (per field):")
    say("  tickets    = tickets the helper ran on")
    say(
        "  proposed   = tickets where the helper filled in one value (with or without a saved value)"
    )
    say("  right      = the proposal is the saved value (capitals and extra spaces ignored)")
    say("  wrong      = the proposal differs from the saved value")
    say("  empty      = the helper proposed nothing, the ticket has a saved value")
    say("  no saved   = the ticket has no saved value for this field, so it cannot be scored")
    say("  right when proposed % = right / (right + wrong)")
    say("  right of all %        = right / tickets with a saved value")
    say("  right + wrong + empty + 2 choices + no saved = tickets")


# ---------------------------------------------------------------- step 5: the shape check
SHAPE_ROWS = (
    "request text present",
    "starts with a header line (date, time, sender)",
    "  sender is a PERSON, NAME or OPERATOR token",
    "  sender is something else (a name or a mailbox)",
    "starts with a date, but not as a header line",
    "more than one header line (several emails)",
    "subject line (Onderwerp or Subject) in the first lines",
    "Type verzoek line",
    "a label written with ** stars",
    "HTML tags",
    "Windows line ends",
    "ITEM codes",
    "PERSON, NAME or OPERATOR tokens",
    "13-digit numbers (not bol SKUs)",
    "bol SKU numbers (29500...)",
    "short description filled",
)
TYPE_LINE = re.compile(r"(?im)^[ \t*]*type verzoek[ \t*]*:")
STAR_LABEL = re.compile(r"(?m)^[ \t]*\*\*[A-Za-z][A-Za-z /().+&-]{1,45}:?\*\*")
TOKEN = re.compile(r"\b(PERSON|NAME|OPERATOR)_?\d+\b")
SENDER_TOKEN = re.compile(r"(?i)\b(person|name|operator)_?\d+\b")
STARTS_WITH_DATE = re.compile(r"^\s*\d{1,4}[-/]\d{1,2}[-/]\d{1,4}")


def shape_of(inc):
    """The yes / no answers of the shape check for one ticket (a set of row names)."""
    yes = set()
    raw = inc.get("request")
    brief = inc.get("briefDescription")
    if isinstance(brief, str) and brief.strip():
        yes.add("short description filled")
    if not isinstance(raw, str) or not raw.strip():
        return yes
    yes.add("request text present")
    if "\r" in raw:
        yes.add("Windows line ends")
    text = raw.replace("\r\n", "\n").replace("\r", "\n")
    if LOOKS_HTML.search(text):
        yes.add("HTML tags")
        text = html_to_text(text)
    text = text.lstrip()
    head = pipeline.HEADER.match(text)
    if head:
        yes.add("starts with a header line (date, time, sender)")
        sender = head.group(2).strip().lower()
        if SENDER_TOKEN.search(sender):
            yes.add("  sender is a PERSON, NAME or OPERATOR token")
        else:
            yes.add("  sender is something else (a name or a mailbox)")
    elif STARTS_WITH_DATE.match(text):
        yes.add("starts with a date, but not as a header line")
    if len(ENTRY_HEAD.findall(text)) > 1:
        yes.add("more than one header line (several emails)")
    body = text[head.end() :] if head else text
    if SUBJECT_LINE.search("\n".join(body.split("\n")[:8])):
        yes.add("subject line (Onderwerp or Subject) in the first lines")
    if TYPE_LINE.search(text):
        yes.add("Type verzoek line")
    if STAR_LABEL.search(text):
        yes.add("a label written with ** stars")
    if pipeline.ITEM.search(text):
        yes.add("ITEM codes")
    if TOKEN.search(text):
        yes.add("PERSON, NAME or OPERATOR tokens")
    numbers = pipeline.RAW_EAN.findall(text)
    if any(not n.startswith("29500") for n in numbers):
        yes.add("13-digit numbers (not bol SKUs)")
    if any(n.startswith("29500") for n in numbers):
        yes.add("bol SKU numbers (29500...)")
    return yes


def advise_mode(counts):
    """Which --text-mode fits the texts, from the counts of the shape check."""
    item, ean = counts["ITEM codes"], counts["13-digit numbers (not bol SKUs)"]
    token = counts["  sender is a PERSON, NAME or OPERATOR token"]
    other = counts["  sender is something else (a name or a mailbox)"]
    if ean > item or other > token:
        return "live"
    return "export"


def shape_check(tickets, text_mode):
    """Step 5: print what the texts and the saved fields look like, as counts. Returns the advice."""
    counts = Counter()
    for inc in tickets:
        counts.update(shape_of(inc))
    total = len(tickets)
    width = max(len(r) for r in SHAPE_ROWS)
    say(f"What the {total} request texts look like (number of tickets):")
    say(f"  {'':<{width}}  {'yes':>5}  {'no':>5}")
    for row in SHAPE_ROWS:
        say(f"  {row:<{width}}  {counts[row]:>5}  {total - counts[row]:>5}")
    say("  (HTML and Windows line ends are counted on the text as it came; the other rows after")
    say("   those two are cleaned, so a Type line inside HTML still counts as yes.)")
    say()
    say("The saved fields (number of tickets):")
    say(f"  {'field':<15} {'filled':>7} {'null':>6} {'missing':>8} {'empty name':>11} {'other':>6}")
    for field, api in COMPARE.items():
        c = Counter(saved_shape(inc, api) for inc in tickets)
        say(
            f"  {field:<15} {c['filled']:>7} {c['null']:>6} {c['missing']:>8} "
            f"{c['empty name']:>11} {c['other']:>6}"
        )
    names = [name_of(inc.get("supplier")).strip() for inc in tickets]
    names = [n for n in names if n]
    like = sum(bool(SUPPLIER_NUMBER.fullmatch(n)) for n in names)
    say(
        f"  Saved Supplier names that look like our number (digits, or digits-r): {like} of {len(names)}"
    )
    advice = advise_mode(counts)
    say()
    say(
        f"Advice: --text-mode {advice}. Tickets with ITEM codes {counts['ITEM codes']}, with "
        f"13-digit numbers {counts['13-digit numbers (not bol SKUs)']}; senders as tokens "
        f"{counts['  sender is a PERSON, NAME or OPERATOR token']}, other senders "
        f"{counts['  sender is something else (a name or a mailbox)']}."
    )
    if advice != text_mode:
        say(
            f"This run uses --text-mode {text_mode}. Consider running again with --text-mode {advice}."
        )
    return advice, bool(names) and like * 2 >= len(names)


# ---------------------------------------------------------------- step 3: the label check
def label_check(reader, lookups):
    """Count how many of our labels are in TOPdesk's own lists. Counts only, no supplier list."""
    plan = (
        ("Category", "/incidents/categories", set(lookups["category"].values())),
        ("Subcategory", "/incidents/subcategories", set(lookups["subcategory"].values())),
        ("Call Type", "/incidents/call_types", {"LVB", "Own"}),
        (
            "Operator Group",
            "/incidents/operatorgroups/lookup",
            # the learned site labels and the compound names of CEVA's warehouse list
            set(lookups["site"].values()) | set(pipeline.WAREHOUSE_SPELLINGS.values()),
        ),
    )
    say(f"  {'field':<15} {'names in TOPdesk':>17} {'our labels':>11} {'ours found':>11}")
    for field, path, ours in plan:
        status, data = reader.get(path)
        if isinstance(data, dict):  # the operator groups come inside {"results": [...]}
            data = data.get("results")
        if status != 200 or not isinstance(data, list):
            say(f"  {field:<15} could not be read (status {status})")
            continue
        theirs = {norm(name_of(item)) for item in data} - {""}
        found = sum(norm(label) in theirs for label in ours)
        say(f"  {field:<15} {len(theirs):>17} {len(ours):>11} {found:>11}")
    say(
        "  A label that is not found can never count as right, so read the table with this in mind."
    )


# ---------------------------------------------------------------- step 6: the helper
def no_proxy_for_ollama():
    """Make every call to Ollama in this program skip the proxy settings of the laptop.

    The meaning model sends the email text to Ollama on this laptop. A proxy set on the laptop
    (company or guest network) must never get that text. The Reader for TOPdesk has its own
    opener and is not changed by this.
    """
    urllib.request.install_opener(
        urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())
    )


def load_field_model(settings):
    """Load the two field models (only with --field-models). Returns the model."""
    host = urllib.parse.urlsplit(OLLAMA_URL).hostname or ""
    if host not in LOCAL_HOSTS:
        raise StopError(
            4, "OLLAMA_URL does not point at this laptop (127.0.0.1), so the field models stay off."
        )
    no_proxy_for_ollama()
    # imported only here, so the default run never loads it
    from ceva_helper.fields.field_model import FieldModel

    model, reason = FieldModel.load(SIM_DIR / "field_model.joblib", settings.get("test_start"))
    if model is None:
        raise StopError(4, f"The field models cannot be used ({reason}).")
    say(f"Field models: ON. {model.describe()}.")
    if model.has_meaning:
        say("The meaning model is asked through Ollama on this laptop. When Ollama does not")
        say("answer, the words model works alone from that ticket on; that is counted below.")
    return model


def _no_ollama(texts):
    """Stands in for Ollama after it failed once: fails at once, so the run does not wait."""
    raise ConnectionError("Ollama was not reachable earlier in this run")


def run_helper(tickets, lookups, zero_code, settings, entry="oldest", field_model=None, names=None):
    """Step 6: clean each text, run the helper, compare. Everything stays in memory.

    Returns a dict of counters and the per-ticket outcomes (outcomes only, never text).
    """
    res = {
        "rules": [],
        "models": [],
        "notes": Counter(),
        "kinds": Counter(),
        "why": Counter(),
        "errors": Counter(),
        "model notes": 0,
        "inside": [],
    }
    train_end = pd.Timestamp(settings.get("train_end") or "2026-07-01")
    for inc in tickets:
        try:
            ticket, notes = to_ticket(inc, entry)
            res["notes"].update(notes)
            result = pipeline.run(ticket, lookups, {}, zero_code)
            row = compare(result, inc, names)
        except Exception as error:  # the message could hold ticket text: count the type only
            res["errors"][f"rules: {type(error).__name__}"] += 1
            continue
        created = ticket["created"]
        inside = created is not pd.NaT and LEARN_START <= created < train_end
        res["inside"].append(inside)
        res["rules"].append(row)
        res["kinds"][str(result["kind"].get("kind"))] += 1
        form, check = result["form"], result["check"]
        type_value = form.get("type", {}).get("value", "").lower().strip()
        site = pipeline.norm_location(form.get("location", {}).get("value", ""))
        res["why"]["Type line found"] += bool(type_value)
        res["why"]["Type line known to our Category rule"] += type_value in lookups["category"]
        res["why"]["Type line known to our Subcategory rule"] += (
            type_value in lookups["subcategory"]
        )
        res["why"]["site line found (Locatie)"] += bool(site)
        res["why"]["site in CEVA's warehouse list"] += site in pipeline.WAREHOUSE_SPELLINGS
        res["why"]["site known to our Operator Group rule"] += (
            site in pipeline.WAREHOUSE_SPELLINGS or site in lookups["site"]
        )
        res["why"]["stream found (LVB or Own)"] += result["kind"].get("stream") is not None
        res["why"]["template recognised"] += check["template"] is not None
        res["why"]["template complete"] += check["complete"] is True
        res["why"]["at least one product code found"] += bool(result["codes"])
        if field_model is None:
            continue
        try:
            with_models = pipeline.run(ticket, lookups, {}, zero_code, field_model=field_model)
            res["models"].append(compare(with_models, inc, names))
            if field_model.note:
                res["model notes"] += 1
                # Ollama gave no answer. Do not wait for it again on every next ticket:
                # for the rest of this run the words model works alone.
                field_model.embed_fn = _no_ollama
        except Exception as error:
            res["errors"][f"field models: {type(error).__name__}"] += 1
    return res


def unseen_labels(rows, tickets):
    """Per field: proposals whose value is not among the saved values of any ticket read."""
    out = {}
    for field, api in COMPARE.items():
        seen = {norm(name_of(inc.get(api))) for inc in tickets} - {""}
        out[field] = sum(1 for r in rows if r["value"][field] and r["value"][field] not in seen)
    return out


def print_results(res, tickets, supplier_ok, with_models):
    """Step 7: print every count of the run."""
    rows = res["rules"]
    say(f"Tickets read: {len(tickets)}. The helper ran on: {len(rows)}.")
    done = res["notes"]
    say(
        "Cleaning done (tickets): "
        f"HTML to text {done['html']}, Windows line ends {done['line ends']}, "
        f"one email taken out of several {done['several emails']}, "
        f"subject line added {done['subject added']}, ** stars removed {done['stars removed']}, "
        f"no request text {done['no text']}, "
        f"creation date not readable {done['date not readable']}."
    )
    print_table("FIXED RULES ONLY", rows, supplier_ok=supplier_ok)
    if with_models:
        print_table(
            "FIXED RULES + THE TWO FIELD MODELS",
            res["models"],
            with_choices=True,
            supplier_ok=supplier_ok,
        )
        say(
            f"  Tickets where the words model worked alone (Ollama gave no answer): {res['model notes']}"
        )
    explain_table()
    if not supplier_ok:
        say()
        say("Supplier cannot be scored by name: fewer than half of the saved Supplier names look")
        say("like our number, so 'wrong' there mostly means 'a name, not a number'.")
    in_name = sum(r["number in name"] for r in rows)
    listed = [r["supplier in list"] for r in rows if r["supplier in list"] is not None]
    if listed:
        say()
        say(
            f"Supplier numbers found in CEVA's supplier list: {sum(listed)} of {len(listed)} "
            "proposals. The Supplier row compares the TOPdesk name from that list."
        )
    say()
    say(f"Supplier, counted as wrong, but our number stands inside the saved name: {in_name}")
    unseen = unseen_labels(rows, tickets)
    say(
        "Proposals with a label that is not a saved value on any ticket read: "
        + ", ".join(f"{field} {n}" for field, n in unseen.items())
    )
    inside = sum(res["inside"])
    say()
    say(
        f"Tickets created inside the learning period (4 Feb 2025 to the end of the learning "
        f"window): {inside} of {len(rows)}."
    )
    if 0 < inside < len(rows):
        outside = [r for r, i in zip(rows, res["inside"], strict=True) if not i]
        print_table(
            "FIXED RULES ONLY, tickets created OUTSIDE the learning period",
            outside,
            supplier_ok=supplier_ok,
        )
    say()
    say("Why a field can stay empty (number of tickets):")
    for name, n in res["why"].items():
        say(f"  {name:<42} {n:>5}")
    say()
    say("Kinds of email (number of tickets):")
    for name, n in res["kinds"].most_common():
        say(f"  {name:<42} {n:>5}")
    say()
    if res["errors"]:
        say("Errors, by type only (these tickets are not in the table):")
        for name, n in res["errors"].most_common():
            say(f"  {name:<42} {n:>5}")
    else:
        say("Errors: 0")


# ---------------------------------------------------------------- the command line
class _Parser(argparse.ArgumentParser):
    """Like argparse, but a wrong option ends with exit code 4 (2 is kept for login problems)."""

    def error(self, message):
        """Print the usage and the problem, then stop with exit code 4."""
        self.print_usage()
        self.exit(4, f"{self.prog}: {message}\n")


def parse_args(argv=None):
    """Read the options from the command line."""
    ap = _Parser(
        prog="ceva-topdesk-test",
        description=(
            "Read-only test of the helper on a TOPdesk test environment. It reads tickets with "
            "read requests only, runs the helper in memory, compares its proposals with the "
            "saved values and prints counts. It changes nothing in TOPdesk, writes no data file and "
            "prints no ticket text."
        ),
        epilog=HELP_END,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    ap.add_argument("--base-url", help="address of the TOPdesk API, like https://<host>/tas/api")
    ap.add_argument(
        "--from",
        dest="date_from",
        metavar="YYYY-MM-DD",
        help="first creation day to read, a UTC day (default: 30 days ago). UTC is one hour "
        "behind Dutch winter time, so a ticket made just after midnight belongs to the day before",
    )
    ap.add_argument(
        "--to",
        dest="date_to",
        metavar="YYYY-MM-DD",
        help="last creation day to read, a UTC day, that day included (default: today)",
    )
    ap.add_argument(
        "--max-tickets",
        type=int,
        default=500,
        help="never read more tickets than this (500); the last page is made smaller to fit",
    )
    ap.add_argument(
        "--page-size", type=int, default=100, help="tickets per request, 1 to 10000 (100)"
    )
    ap.add_argument(
        "--text-mode",
        choices=pipeline.TEXT_MODES,
        default="export",
        help="export = ITEM and PERSON tokens like CEVA's export (default); live = 13-digit "
        "product numbers and real-looking sender names. The shape check advises which fits.",
    )
    ap.add_argument(
        "--entry",
        choices=("oldest", "newest", "whole"),
        default="oldest",
        help="which email to use when one request text holds several: the oldest (default, the "
        "email that made the ticket), the newest, or the whole text as it is",
    )
    ap.add_argument(
        "--shape-only",
        action="store_true",
        help="stop after the shape check (the helper does not run)",
    )
    ap.add_argument(
        "--labels",
        action="store_true",
        help="also read TOPdesk's lists of categories, subcategories, call types and operator "
        "groups and count how many of our labels are in them (never the supplier list)",
    )
    ap.add_argument(
        "--field-models",
        action="store_true",
        help="OFF by default. Only with CEVA's agreement: also run the words model and the "
        "meaning model (field_model.joblib in folder 10; the meaning model needs Ollama on "
        "this laptop). Prints the table for the rules only and for rules + models.",
    )
    ap.add_argument(
        "--drop-extra-fields",
        action="store_true",
        help="when TOPdesk sends fields that were not asked: go on without them instead of "
        "stopping (a caller field always stops the run)",
    )
    ap.add_argument(
        "--no-id",
        action="store_true",
        help="do not ask for TOPdesk's internal ticket id (nine fields instead of ten); a ticket "
        "read twice is then found by its ticket number",
    )
    ap.add_argument(
        "--dry-run",
        action="store_true",
        help="practise on a MADE-UP fake TOPdesk on this laptop (127.0.0.1); no login is asked",
    )
    ap.add_argument(
        "--supplier-file",
        metavar="PATH",
        help="CEVA's supplier list file (supplier number -> TOPdesk name); default: the "
        "environment variable CEVA_SUPPLIER_FILE, else the SUPPLIERS dictionary in suppliers.py "
        "(in src/ceva_helper/lists) when it is filled, else "
        "<CEVA_DATA_DIR>/03 Reference/Suppliers V2.xlsx",
    )
    ap.add_argument(
        "--dry-run-shape",
        choices=("export", "live", "html", "crlf", "mixed"),
        default="export",
        help="shape of the made-up emails in the dry run (default export)",
    )
    a = ap.parse_args(argv)
    if not a.dry_run and not a.base_url:
        ap.error("give --base-url https://<host>/tas/api, or use --dry-run")
    if a.dry_run and a.base_url:
        ap.error("--dry-run uses its own made-up server: leave --base-url out")
    if not 1 <= a.page_size <= 10000:
        ap.error("--page-size must be between 1 and 10000")
    if a.max_tickets < 1:
        ap.error("--max-tickets must be 1 or more")
    return a


def date_window(a):
    """The creation date range as two UTC texts for the filter: [from 00:00, the day after 'to')."""
    try:
        if a.dry_run:  # the made-up tickets live in January 2030
            first = date.fromisoformat(a.date_from) if a.date_from else date(2030, 1, 1)
            last = date.fromisoformat(a.date_to) if a.date_to else date(2030, 1, 31)
        else:
            last = date.fromisoformat(a.date_to) if a.date_to else datetime.now(UTC).date()
            first = date.fromisoformat(a.date_from) if a.date_from else last - timedelta(days=30)
    except ValueError:
        raise StopError(4, "--from and --to must be dates like 2026-11-12") from None
    if first > last:
        raise StopError(4, "--from must not be later than --to")
    end = last + timedelta(days=1)
    return f"{first:%Y-%m-%d}T00:00:00Z", f"{end:%Y-%m-%d}T00:00:00Z", first, last


NO_HIDING = (
    "This window cannot hide the token while you type. Start the test in PowerShell or "
    "Windows Terminal. Do not pipe input into it, and do not use Git Bash, a notebook or the "
    "run window of an editor."
)


def plain_terminal():
    """True when the keyboard is a real terminal, so the token can be typed hidden."""
    return sys.stdin is not None and sys.stdin is sys.__stdin__ and sys.stdin.isatty()


def ask_login():
    """Ask the login name and the application token (hidden). Returns (name, token)."""
    if not plain_terminal():
        raise StopError(4, NO_HIDING)
    try:
        user = input("TOPdesk login name of the API account: ").strip()
        with warnings.catch_warnings():
            # getpass warns when it cannot hide the typing. Make that warning stop the run
            # before a single character of the token is read.
            warnings.simplefilter("error", getpass.GetPassWarning)
            token = getpass.getpass("Application token (not shown while you type): ").strip()
    except (EOFError, getpass.GetPassWarning):
        raise StopError(4, NO_HIDING) from None
    if not user or not token:
        raise StopError(
            4, "The login name and the token must not be empty. Nothing was sent to TOPdesk."
        )
    return user, token


def run_all(a):
    """All the steps, in order. Returns the exit code."""
    warnings.simplefilter("ignore")  # a warning text must never reach the screen
    pipeline.TEXT_MODE = a.text_mode  # the switch, for every helper function in this program
    os.environ["CEVA_TEXT_MODE"] = a.text_mode
    start_iso, end_iso, first, last = date_window(a)
    say(
        "READ-ONLY TEST OF THE HELPER. Counts only. No data file is written. TOPdesk is not changed."
    )
    say(f"Text mode: {pipeline.TEXT_MODE}. Email used when a text holds several: {a.entry}.")
    say(
        f"Field models: {'ON (asked with --field-models)' if a.field_models else 'off'}. Draft message: off."
    )
    say(f"Tickets created from {first} to {last} (UTC days), at most {a.max_tickets}.")
    fields = FIELDS[1:] if a.no_id else FIELDS
    say(f"Fields asked from TOPdesk ({len(fields)}): {', '.join(fields)}.")

    step("Step 1 of 7: our rules data (local, read-only)")
    lookups, zero_code, settings = load_store()
    names, note = load_supplier_names(a.supplier_file)
    say(note + ".")
    model = load_field_model(settings) if a.field_models and not a.shape_only else None
    if model is not None and a.text_mode == "live":
        say("Note: the field models learned from export text. With --text-mode live their counts")
        say("are untested; report the FIXED RULES ONLY table as the result.")

    fake = None
    try:
        step("Step 2 of 7: login check")
        if a.dry_run:
            # the made-up server, dry run only
            from ceva_helper.topdesk.fake_server import FakeTopdesk

            fake = FakeTopdesk(a.dry_run_shape, lookups).start()
            say("DRY RUN: a MADE-UP fake TOPdesk runs on this laptop (127.0.0.1). Every ticket in")
            say(
                f"it is invented. Shape of the made-up emails: {a.dry_run_shape}. No login is asked."
            )
            reader = Reader(fake.base_url, fake.user, fake.token)
        else:
            base = check_base_url(a.base_url)
            say(f"Address: {base}")
            if not base.endswith("/tas/api"):
                say("Note: the address does not end with /tas/api. That is the usual ending.")
            user, token = ask_login()
            reader = Reader(base, user, token)
            del token
        login_check(reader)

        step("Step 3 of 7: label check")
        if a.labels:
            label_check(reader, lookups)
        else:
            say("Skipped (give --labels to run it).")

        step("Step 4 of 7: read the ticket list")
        tickets, info = list_tickets(
            reader, start_iso, end_iso, a.page_size, a.max_tickets, a.drop_extra_fields, fields
        )
        say(
            f"Tickets read: {len(tickets)} in {info['pages']} page(s). Read twice and skipped: "
            f"{info['read twice']}. Read requests sent so far: {reader.calls}."
        )
        if info["not a ticket"]:
            say(f"Items in the answer that were not a ticket, skipped: {info['not a ticket']}.")
        if info["stopped at the page cap"]:
            say(
                f"Stopped after {info['pages']} pages: TOPdesk kept saying there are more tickets "
                f"but sent too few new ones (read twice: {info['read twice']}). Tell your TOPdesk admin."
            )
        elif info["stopped at the limit"] or len(tickets) >= a.max_tickets:
            say(
                f"The limit of {a.max_tickets} tickets was reached; there may be more (--max-tickets)."
            )
        say("Check if this is the number of test tickets that were made. If it is lower: the")
        say("account's filters can hide tickets, archived tickets are not listed, or the dates")
        say("are outside --from / --to.")
    finally:
        if fake is not None:
            fake.stop()
    if not tickets:
        say("No tickets, so there is nothing to check. Try a wider --from / --to.")
        return 0

    step("Step 5 of 7: shape check")
    _advice, supplier_ok = shape_check(tickets, a.text_mode)
    supplier_ok = supplier_ok or names is not None  # names from CEVA's list compare
    if a.shape_only:
        say()
        say("Stopped after the shape check (--shape-only). The helper did not run.")
        return 0

    step("Step 6 of 7: run the helper in memory")
    res = run_helper(tickets, lookups, zero_code, settings, a.entry, model, names)
    say(f"Done: {len(res['rules'])} tickets, errors {sum(res['errors'].values())}.")

    step("Step 7 of 7: the counts")
    print_results(res, tickets, supplier_ok, model is not None)
    say()
    say("End. Nothing was saved and nothing was changed in TOPdesk. Note the counts by hand.")
    return 0


def main(argv=None):
    """Run the test and return the exit code. Every problem ends with a plain sentence."""
    try:
        return run_all(parse_args(argv))
    except StopError as stop:
        say()
        say(f"STOPPED ({STEP}): {stop.message}")
        return stop.code
    except KeyboardInterrupt:
        say()
        say("Stopped with Ctrl+C. Nothing was saved and nothing was changed in TOPdesk.")
        return 130
    except Exception as error:  # the message could hold ticket text: show the type and place only
        say()
        say(f"STOPPED ({STEP}): unexpected error of type {type(error).__name__}.")
        for frame in traceback.extract_tb(error.__traceback__)[-3:]:
            say(f"  in {Path(frame.filename).name}, line {frame.lineno}, function {frame.name}")
        say("Nothing was saved and nothing was changed in TOPdesk.")
        return 3


if __name__ == "__main__":
    sys.exit(main())

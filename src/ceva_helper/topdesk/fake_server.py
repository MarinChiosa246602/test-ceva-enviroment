"""A MADE-UP fake TOPdesk for practising the read-only test. Nothing in it is real.

It is a tiny web server on this laptop only (127.0.0.1, a free port). It answers the same paths,
in the same shapes, as the TOPdesk incident API (spec 4.2.10) that the read-only test uses:

    /tas/api/incidents/call_types            a list of {id, name}
    /tas/api/incidents/categories            a list of {id, name}
    /tas/api/incidents/subcategories         a list of {id, name, category: {id, name}}
    /tas/api/incidents/operatorgroups/lookup an object {"results": [{id, name}]}
    /tas/api/incidents                       the ticket list, with the parameters query (only a
                                             creationDate range), fields, pageStart, pageSize,
                                             sort and dateFormat

Like TOPdesk it answers 200 (last page), 206 (more pages follow), 204 (nothing found, no body),
400 (bad parameters), 401 (wrong login) and, on request, 403 (no permission). It only answers
read requests; any other kind of request gets 405 and is counted, so a test can prove none came.

Every ticket is invented: senders are "Made-up Sender", suppliers are "Made-up supplier", ticket
numbers start with M0000. Every ticket also has a made-up caller, so a test can prove that the
read-only test never asks for it. The labels (categories, sites) are taken from the lookups the
caller passes in, so the helper's rules give right and wrong proposals. Run alone, it takes them
from the rules file (src/ceva_helper/core/rules/learned_rules.json), as the read-only test does.

Shapes of the request text (choose one):
    export  like CEVA's anonymised export: ITEM and PERSON tokens
    live    13-digit product numbers, a bol SKU and a sender with a real-looking made-up name
    html    the same email with HTML tags
    crlf    the export shape with Windows line endings
    mixed   several emails in one text, and the subject only in the short description

Used by:  ceva-topdesk-test --dry-run   (starts this server inside the same program)
Alone:    uv run ceva-fake-topdesk --shape export
          It prints its address, a made-up login and the command for a second PowerShell window,
          and runs until you press Ctrl+C.
"""

import argparse
import base64
import json
import os
import secrets
import sys
import threading
import uuid
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from ceva_helper.core.settings import RULES_FILE

# The fields TOPdesk sends only when asked as '<field>.name' (same list as readonly_test.LINKED).
LINKED = ("category", "subcategory", "callType", "operatorGroup", "supplier")

SHAPES = ("export", "live", "html", "crlf", "mixed")
PREFIX = "/tas/api"
FAKE_USER = "made-up-reader"
FIRST_DAY = datetime(2030, 1, 1, 8, 0, tzinfo=UTC)  # a made-up creation day, far in the future

# Used when no lookups are given (the same made-up labels as the made-up helper store).
DEFAULT_LOOKUPS = {
    "category": {
        "hermeting": "Cat Meten",
        "missende items": "Cat Inbound",
        "voorraadcontrole": "Cat Voorraad",
    },
    "subcategory": {},
    "site": {"BFC1": "BFC1", "BFC2": "BFC2", "BFCXL": "BFC XL"},
}


def _id(kind, name):
    """A stable made-up id for a label."""
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"made-up/{kind}/{name}"))


def _ref(kind, name):
    """A linked field the way TOPdesk sends it: {id, name}."""
    return {"id": _id(kind, name), "name": name}


def _email(shape, i, created, type_text, site_text, stream_line, with_form):
    """The made-up request text of one ticket in the chosen shape."""
    local = created + timedelta(hours=1)  # Dutch winter time, as TOPdesk would show it
    stamp = f"{local:%d-%m-%Y} {local.hour}:{local:%M}"
    subject = f"Made-up request {i}"
    if shape == "live":
        sender = f"Made-up Sender {i % 7}"
        product = f"8710000{i:06d}"  # 13 digits, invented
        extra = f" bol SKU 29500{i:08d}."  # a bol SKU is not a product
    else:
        sender = f"PERSON_{i % 7}"
        product = f"ITEM9{i:08d}"
        extra = ""
    lines = []
    if with_form:
        lines += [f"Type verzoek: {type_text}", f"Locatie: {site_text}"]
        if stream_line:
            lines.append(stream_line)
    lines.append(f"Kunnen jullie dit product nakijken? {product} 2x.{extra}")
    closing = ["Met vriendelijke groet,", sender]

    if shape == "html":
        rows = "".join(f"<div>{line}</div>" for line in lines[:-1])
        return (
            f"<html><body><p>Onderwerp:&nbsp;{subject}</p>{rows}"
            f"<table><tr><td>Vraag:</td><td>{lines[-1]}</td></tr></table>"
            f"<p>Dank &amp; groet<br>{closing[0]}<br>{closing[1]}</p></body></html>"
        )
    if shape == "mixed":
        # No subject line in the text: the subject is only in the short description.
        first = "\n".join([f"{stamp} {sender}:", *lines, *closing])
        later = created + timedelta(days=1, hours=1)
        reply = "\n".join(
            [
                f"{later:%d-%m-%Y} {later.hour}:{later:%M} OPERATOR_3:",
                "Dank voor je bericht, we kijken ernaar.",
                "Met vriendelijke groet,",
                "OPERATOR_3",
            ]
        )
        # Even tickets have the newest email on top, odd tickets the oldest on top.
        return reply + "\n" + first if i % 2 == 0 else first + "\n" + reply
    text = "\n".join([f"{stamp} {sender}:", f"Onderwerp: {subject}", *lines, *closing])
    return text.replace("\n", "\r\n") if shape == "crlf" else text


def make_incidents(shape="export", lookups=None, count=120):
    """Invent `count` tickets. Returns a list of dicts shaped like TOPdesk incidents.

    The tickets come in a fixed pattern of twelve, so the dry run shows every outcome:
    right, wrong, empty (nothing proposed) and no saved value.
    """
    if shape not in SHAPES:
        raise ValueError(f"shape must be one of {SHAPES}")
    lookups = lookups or DEFAULT_LOOKUPS
    types = list(lookups.get("category", {}).items()) or list(DEFAULT_LOOKUPS["category"].items())
    sites = list(lookups.get("site", {}).items()) or list(DEFAULT_LOOKUPS["site"].items())
    subs = lookups.get("subcategory", {})
    out = []
    for i in range(count):
        kind = i % 12
        type_key, category = types[i % len(types)]
        site_key, group = sites[i % len(sites)]
        subcategory = subs.get(type_key, f"Made-up subcategory {i % 2 + 1}")
        created = FIRST_DAY + timedelta(hours=i // 2)  # two tickets share every creation time
        seller = 100000 + i
        call_type, supplier = "LVB", f"{seller}-r"
        stream_line, with_form = f"Seller ID: {seller}", True
        type_text, site_text = type_key.capitalize(), site_key
        if kind == 6:  # the saved Category and queue differ from what the email says
            category = types[(i + 1) % len(types)][1]
            group = sites[(i + 1) % len(sites)][1]
        elif kind == 7:  # bol's own stock, the saved supplier is a name with the number in it
            call_type, supplier = "Own", "9001 Made-up supplier"
            stream_line = "Leverancier: 9001 Made-up supplier"
        elif kind == 8:  # bol's own stock, no supplier line
            call_type, supplier, stream_line = "Own", None, "Owner: BOL"
        elif kind == 9:  # free text, no form lines
            with_form = False
        elif kind == 10:  # a type and a site our rules do not know
            type_text, site_text = "Made-up type", "Made-up hal"
        inc = {
            "id": str(uuid.UUID(int=i + 1)),
            "number": f"M0000 {i:04d}",
            "status": "firstLine",
            "briefDescription": f"Made-up request {i}",
            "request": _email(shape, i, created, type_text, site_text, stream_line, with_form),
            "creationDate": created,
            "caller": {"dynamicName": "Made-up Caller", "email": "made-up@example.invalid"},
            "category": _ref("category", category),
            "subcategory": _ref("subcategory", subcategory),
            "callType": _ref("callType", call_type),
            "operatorGroup": _ref("operatorGroup", group),
            "supplier": None if supplier is None else _ref("supplier", supplier),
        }
        if kind == 11:  # nothing saved, in the three ways an empty field can look
            inc["category"] = None
            del inc["subcategory"]
            inc["callType"] = {"id": _id("callType", "empty"), "name": ""}
            inc["operatorGroup"] = None
            inc["supplier"] = None
        if i == 17:  # one ticket without any request text
            inc["request"] = None
        out.append(inc)
    return out


def _date_text(value, iso):
    """A creation date the way TOPdesk writes it, in the new or the old format."""
    if iso:
        return value.strftime("%Y-%m-%dT%H:%M:%SZ")
    return value.strftime("%Y-%m-%dT%H:%M:%S.000+0000")


def _range(query):
    """Read 'creationDate=ge=A;creationDate=lt=B'. Returns (A, B), (None, None) or raises."""
    if not query:
        return None, None
    low = high = None
    for part in query.split(";"):
        field, op, value = part.partition("=ge=") if "=ge=" in part else part.partition("=lt=")
        if field != "creationDate" or not value:
            raise ValueError("only a creationDate range is supported")
        when = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if op == "=ge=":
            low = when
        else:
            high = when
    return low, high


class FakeTopdesk(ThreadingHTTPServer):
    """The fake server. It keeps its made-up tickets and a list of the requests it received."""

    daemon_threads = True

    def __init__(self, shape="export", lookups=None, count=120, forbid=False, all_fields=False):
        """Invent the tickets and listen on a free port of this laptop only.

        forbid:     answer 403 on the ticket list (an account without read permission)
        all_fields: ignore the 'fields' parameter and send whole tickets (a misbehaving server)
        """
        super().__init__(("127.0.0.1", 0), _Handler)
        self.lookups = lookups or DEFAULT_LOOKUPS
        self.incidents = make_incidents(shape, self.lookups, count)
        self.user = FAKE_USER
        self.token = secrets.token_hex(8)  # a made-up token, new on every start
        self.forbid = forbid
        self.all_fields = all_fields
        self.seen = []  # (method, path, parameters) of every request, for the tests
        self.base_url = f"http://127.0.0.1:{self.server_address[1]}{PREFIX}"

    def start(self):
        """Serve in the background until stop() is called."""
        threading.Thread(target=self.serve_forever, daemon=True).start()
        return self

    def stop(self):
        """Stop serving and free the port."""
        self.shutdown()
        self.server_close()


class _Handler(BaseHTTPRequestHandler):
    """Answers one request."""

    def log_message(self, format, *args):  # noqa: A002  (the name comes from the base class)
        """Print nothing."""

    def _send(self, status, payload=None, headers=None):
        body = b"" if payload is None else json.dumps(payload).encode("utf-8")
        self.send_response(status)
        for name, value in (headers or {}).items():
            self.send_header(name, value)
        if body:
            self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _refuse(self):
        """Any request that is not a read request: count it and answer 405."""
        self.server.seen.append((self.command, urlsplit(self.path).path, {}))
        self.rfile.read(int(self.headers.get("Content-Length") or 0))  # read it, then throw it away
        self._send(405)

    do_POST = do_PUT = do_PATCH = do_DELETE = _refuse  # noqa: N815  (names set by http.server)

    def do_GET(self):  # noqa: N802  (the name is set by http.server)
        """Answer a read request."""
        srv = self.server
        url = urlsplit(self.path)
        params = {k: v[0] for k, v in parse_qs(url.query).items()}
        srv.seen.append(("GET", url.path, params))
        expected = base64.b64encode(f"{srv.user}:{srv.token}".encode()).decode()
        if self.headers.get("Authorization") != "Basic " + expected:
            return self._send(401)
        if not url.path.startswith(PREFIX + "/"):
            return self._send(404)
        path = url.path[len(PREFIX) :]
        cats = list(dict.fromkeys(srv.lookups.get("category", {}).values()))
        groups = list(dict.fromkeys(srv.lookups.get("site", {}).values()))
        if path == "/incidents/call_types":
            return self._send(200, [_ref("callType", n) for n in ("LVB", "Own")])
        if path == "/incidents/categories":
            return self._send(200, [_ref("category", n) for n in cats])
        if path == "/incidents/subcategories":
            pairs = {
                (i["subcategory"]["name"], i["category"]["name"])
                for i in srv.incidents
                if i.get("subcategory") and i.get("category")
            }
            return self._send(
                200,
                [
                    {**_ref("subcategory", sub), "category": _ref("category", cat)}
                    for sub, cat in sorted(pairs)
                ],
            )
        if path == "/incidents/operatorgroups/lookup":
            return self._send(200, {"results": [_ref("operatorGroup", n) for n in sorted(groups)]})
        if path == "/incidents":
            return self._list(params)
        return self._send(404)

    def _list(self, params):
        """The ticket list: filter on the creation date, sort, cut one page, keep the fields."""
        srv = self.server
        if srv.forbid:
            return self._send(403)
        try:
            low, high = _range(params.get("query", ""))
            start = int(params.get("pageStart", 0))
            size = int(params.get("pageSize", 10))
            if start < 0 or not 1 <= size <= 10000:
                raise ValueError("page out of range")
        except ValueError:
            return self._send(400)
        rows = [
            i
            for i in srv.incidents
            if (low is None or i["creationDate"] >= low)
            and (high is None or i["creationDate"] < high)
        ]
        rows.sort(key=lambda i: (i["creationDate"], i["id"]))
        if not params.get("sort", "").startswith("creationDate:asc"):
            rows.reverse()  # without a sort order TOPdesk gives the newest first
        page = rows[start : start + size]
        if not page:
            return self._send(204)
        wanted = None if srv.all_fields else params.get("fields")
        asked = None if wanted is None else wanted.split(",")
        iso = params.get("dateFormat") == "iso8601"
        out = []
        for inc in page:
            # like the real TOPdesk: a linked field comes only when asked as '<field>.name'
            item = {
                k: v
                for k, v in inc.items()
                if asked is None or (f"{k}.name" if k in LINKED else k) in asked
            }
            if "creationDate" in item:
                item["creationDate"] = _date_text(item["creationDate"], iso)
            out.append(item)
        if start + size < len(rows):
            nxt = f"{srv.base_url}/incidents?pageStart={start + size}&pageSize={size}"
            return self._send(206, out, {"x-next-page-url": nxt})
        return self._send(200, out)


def rules_lookups():
    """The labels of the rules file the read-only test uses without a data folder, or None.

    Run alone, the fake TOPdesk saves these labels, so the read-only test against it gives the
    same counts as its --dry-run. The tickets stay made up.
    """
    env = (os.environ.get("CEVA_RULES_FILE") or "").strip()
    path = Path(env) if env else RULES_FILE
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return {name: dict(data[name]) for name in ("category", "subcategory", "site")}
    except (OSError, ValueError, KeyError, TypeError):
        return None  # then the made-up labels of DEFAULT_LOOKUPS


def main(argv=None):
    """Run the fake TOPdesk alone (ceva-fake-topdesk), to practise the login prompt of the test."""
    ap = argparse.ArgumentParser(
        prog="ceva-fake-topdesk",
        description="A made-up fake TOPdesk on this laptop only (127.0.0.1). Nothing is real.",
    )
    ap.add_argument("--shape", choices=SHAPES, default="export", help="shape of the email text")
    ap.add_argument("--count", type=int, default=120, help="number of made-up tickets")
    a = ap.parse_args(argv)
    server = FakeTopdesk(a.shape, rules_lookups(), a.count)
    print("MADE-UP fake TOPdesk. Every ticket, name and number in it is invented.")
    print("Address    :", server.base_url)
    print("Login name :", server.user)
    print("Token      :", server.token, "(made up, new on every start)")
    print("Tickets    :", len(server.incidents), "created from 2030-01-01, shape:", a.shape)
    print("In a second PowerShell window (the made-up tickets live in January 2030):")
    print(
        "  uv run ceva-topdesk-test "
        f"--base-url {server.base_url} --no-id --from 2030-01-01 --to 2030-01-31"
    )
    print("Press Ctrl+C to stop.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("Stopped.")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())

r"""CEVA SSA data quality checks (re-runnable).

Measures the CEVA data against data quality dimensions. Every rule gets a KPI:
the percentage of records that pass the rule.

Writes:
  data_quality/dq_results.json                       rules, KPIs, summary, trends, notes (no raw values)
  data_quality/dq_history.csv                        one row per delivery: dates, scores, KPI per rule
  data_quality/charts/*.png                          four charts (200 dpi)
  CEVA shared data/12 Data quality checks/exceptions_<rule_id>.csv
                                                     full exception list per WARN or FAIL rule
                                                     (local and git-ignored; may hold Call Numbers)

Run (PowerShell):
  Set-Location <the repository folder>   (and set CEVA_DATA_DIR, see src/ceva_helper/core/settings.py)
  $env:PYTHONIOENCODING = "utf-8"
  uv run python research\\data_quality.py
  (new export: add --tickets "<path to xlsx>" --text "<path to csv>" --delivery YYYY-MM-DD)

Privacy: the script prints counts only. Problem descriptions use value SHAPES
(letters -> a, digits -> 9), never raw values. Thresholds are our proposal, to agree with CEVA.
"""

import argparse
import csv
import datetime as dt
import json
import math
import re
import sys
import time
from pathlib import Path

import matplotlib
import numpy as np
import pandas as pd

from ceva_helper.core.pipeline import HEADER, clean_email, read_form, stream_from_form
from ceva_helper.core.settings import DATA_DIR

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib import font_manager  # noqa: E402

T0 = time.time()
ROOT = Path(__file__).resolve().parent.parent  # the repository folder (this file is in research/)
DATA = DATA_DIR  # set with CEVA_DATA_DIR (see src/ceva_helper/core/settings.py)
OUT = ROOT / "data_quality"
CHARTS = OUT / "charts"
EXC_DIR = DATA / "12 Data quality checks"
for p in (OUT, CHARTS, EXC_DIR):
    p.mkdir(parents=True, exist_ok=True)

FILES = {
    "tickets_main": DATA / "01 Tickets" / "2026-10-05 Logged tickets 2025-2026 (with Site).xlsx",
    "tickets_0210": DATA / "01 Tickets" / "2026-10-02 Logged tickets 2025-2026.xlsx",
    "tickets_0928": DATA
    / "01 Tickets"
    / "2026-09-28 Logged tickets 2025-2026 (first line call).csv",
    "text": DATA
    / "02 Request and Action text"
    / "2026-10-03 Requests-actions 2025-2026 (anonymized, UTF-8).csv",
    "closure_ref": DATA / "03 Reference" / "2026-09-28 Closure codes - TOPdesk.xlsx",
    "suppliers": DATA / "03 Reference" / "2026-10-02 Suppliers.xlsx",
    "sample": DATA / "05 Sample (one day)" / "sample ceva data.xlsx",
}
ap = argparse.ArgumentParser(description="CEVA SSA data quality checks")
ap.add_argument(
    "--tickets", help="main ticket xlsx (sheet 'first line call'); default: the 5 Oct 2026 file"
)
ap.add_argument("--text", help="Request and Action text csv (UTF-8); default: the 3 Oct 2026 file")
ap.add_argument(
    "--delivery", help="delivery date of the main ticket file, YYYY-MM-DD; default 2026-10-05"
)
ARGS = ap.parse_args()
if ARGS.tickets:
    FILES["tickets_main"] = Path(ARGS.tickets)
if ARGS.text:
    FILES["text"] = Path(ARGS.text)
FN = {k: v.name for k, v in FILES.items()}

EXPORT_DATE = pd.Timestamp(ARGS.delivery or "2026-10-05")  # delivery date of the main ticket file
EXPORT_LABEL = f"{EXPORT_DATE.day} {EXPORT_DATE.strftime('%b %Y')}"
EXPORT_0210 = pd.Timestamp("2026-10-02")  # first delivery of the same tickets
PERIOD_START = pd.Timestamp("2025-01-01")
SWITCH = pd.Timestamp("2025-02-04")  # CEVA switched to the 34 current closure codes
COMPLETED = {"Afgemeld", "Gereed gemeld"}
CN_RE = re.compile(r"M\d{4} \d{4}")
SUP_RE = re.compile(r"\d+(-[rR])?")
OLD_CODE_RE = re.compile(r"^\d+(\.\d+)+\s")
RAW13 = re.compile(r"(?<!\d)\d{13}(?!\d)")
EMAIL = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9\-]+(?:\.[A-Za-z0-9\-]+)*\.[A-Za-z]{2,}\b")
MASKED_LOCAL = re.compile(r"-?[A-Za-z]+_\d+")
ITEM_RE = re.compile(r"\bITEM\d{9}\b")
MAX_CODES = 28
MAX_LEAD_DAYS = 90
DUP_WINDOW_H = 24
DUP_MIN_LEN = 30
TREND_RULES = ["CO-08", "UN-03", "VA-05", "CS-03", "CS-04", "AC-02", "RE-03"]

DIMENSIONS = [
    "Availability",
    "Completeness",
    "Uniqueness",
    "Validity",
    "Consistency",
    "Integrity",
    "Accuracy",
    "Reasonableness",
    "Timeliness",
]


def shape(v, n=20):
    """Value shape only: letters -> a, digits -> 9. Never the raw value."""
    s = str(v)
    s = re.sub(r"[A-Za-z]", "a", s)
    s = re.sub(r"\d", "9", s)
    s = re.sub(r"\s+", " ", s)
    return s[:n] + ("..." if len(s) > n else "")


def filled(s):
    """Filled = not missing and, for text, not only spaces."""
    if s.dtype == object:
        return s.notna() & (s.astype(str).str.strip() != "")
    return s.notna()


def norm_val(v):
    """Turn one cell into comparable text (missing becomes an empty string)."""
    try:
        if pd.isna(v):
            return ""
    except (TypeError, ValueError):
        pass
    if isinstance(v, (pd.Timestamp, dt.datetime)):
        return pd.Timestamp(v).strftime("%Y-%m-%d %H:%M")
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    s = str(v).replace("\u00a0", " ")
    return re.sub(r"\s+", " ", s).strip()


def easter(year):
    """Easter Sunday (Gregorian, anonymous algorithm)."""
    a, b, c = year % 19, year // 100, year % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l_ = (32 + 2 * e + 2 * i - h - k) % 7
    m_ = (a + 11 * h + 22 * l_) // 451
    month = (h + l_ - 7 * m_ + 114) // 31
    day_ = ((h + l_ - 7 * m_ + 114) % 31) + 1
    return pd.Timestamp(year, month, day_)


def dutch_holidays(years):
    """Dutch public holidays.

    New Year, Easter Monday, King's Day, Liberation Day in lustrum years,
    Ascension Day, Whit Monday, Christmas and Boxing Day.
    """
    out = {}
    for y in years:
        e = easter(y)
        kd = pd.Timestamp(y, 4, 27)
        if kd.dayofweek == 6:
            kd = pd.Timestamp(y, 4, 26)
        out.update(
            {
                pd.Timestamp(y, 1, 1): "New Year's Day",
                e + pd.Timedelta(days=1): "Easter Monday",
                kd: "King's Day",
                e + pd.Timedelta(days=39): "Ascension Day",
                e + pd.Timedelta(days=50): "Whit Monday",
                pd.Timestamp(y, 12, 25): "Christmas Day",
                pd.Timestamp(y, 12, 26): "Boxing Day",
            }
        )
        if y % 5 == 0:
            out[pd.Timestamp(y, 5, 5)] = "Liberation Day"
    return out


def ean13_ok(s):
    """True when a 13-digit string passes the EAN-13 check digit."""
    d = [int(c) for c in s]
    return (10 - sum(x * (3 if i % 2 else 1) for i, x in enumerate(d[:12])) % 10) % 10 == d[12]


# ======================================================================== load
print("Loading files ...")
avail = []  # one record per expected file
loaded = {}
EXPECTED_COLS = {
    "tickets_main": [
        "Call Number",
        "Date/time of creation",
        "Category",
        "Subcategory",
        "Call Type",
        "Operator Group",
        "Suppliers.SupplierID",
        "Site (Caller)",
        "Status",
        "Closure Code",
        "Completion Date",
    ],
    "tickets_0210": ["Call Number", "Date/time of creation", "Suppliers.SupplierID"],
    "tickets_0928": ["Call Number", "Date/time of creation"],
    "text": ["naam", "verzoek", "actie"],
    "closure_ref": [],
    "suppliers": ["Supplier ID"],
    "sample": [
        "Call Number",
        "Category",
        "Subcategory",
        "Closure Code",
        "Call Type",
        "Operator Group",
    ],
}


def _read(key):
    p = FILES[key]
    if key in ("tickets_main", "tickets_0210"):
        return pd.read_excel(p, sheet_name="first line call")
    if key == "tickets_0928":
        return pd.read_csv(
            p, dtype=str, keep_default_na=False, encoding="utf-8-sig", sep=None, engine="python"
        )
    if key == "text":
        return pd.read_csv(p, dtype=str, keep_default_na=False, encoding="utf-8-sig")
    if key == "closure_ref":
        return pd.read_excel(p, header=None)
    if key == "suppliers":
        return pd.read_excel(p)
    if key == "sample":
        return pd.read_excel(p, sheet_name="tickets")


for key in FILES:
    rec = {
        "file": FN[key],
        "present": FILES[key].exists(),
        "readable": False,
        "columns_ok": False,
        "rows": 0,
    }
    if rec["present"]:
        try:
            d = _read(key)
            loaded[key] = d
            rec["readable"] = True
            rec["rows"] = int(len(d))
            rec["columns_ok"] = all(c in d.columns for c in EXPECTED_COLS[key])
        except Exception as e:  # noqa: BLE001
            rec["error"] = type(e).__name__
    avail.append(rec)
print(f"  files loaded ({time.time() - T0:.0f} s)")

raw = loaded["tickets_main"].copy()
raw["_row"] = raw.index + 2  # Excel row number (header is row 1)
data_cols = [c for c in raw.columns if c != "_row"]
U = raw.drop_duplicates(subset=data_cols).copy()  # unique tickets
U["_cn"] = U["Call Number"].astype(str).str.strip()
U["_key"] = U["_cn"]
U["created"] = pd.to_datetime(U["Date/time of creation"], errors="coerce")
U["completed"] = pd.to_datetime(U["Completion Date"], errors="coerce")
U["month"] = U["created"].dt.to_period("M")
U["status"] = U["Status"].astype(str).str.strip()
U["is_completed"] = U["status"].isin(COMPLETED)
U["sid"] = (
    U["Suppliers.SupplierID"]
    .map(lambda v: str(v).strip() if pd.notna(v) and str(v).strip() else None)
    .astype(object)
)

tx = loaded["text"].copy()
tx["_row"] = tx.index + 2
tx["_key"] = tx["naam"].astype(str).str.strip()
tx["_valid_key"] = tx["_key"].map(lambda s: bool(CN_RE.fullmatch(s)))
tx["_dup_key"] = tx["_key"].duplicated(keep="first")
tx_ok = tx[tx["_valid_key"] & ~tx["_dup_key"]]

T = U.merge(
    tx_ok[["_key", "_row", "verzoek", "actie"]].rename(columns={"_row": "_trow"}),
    on="_key",
    how="left",
)
T.index = U.index
T["has_text"] = T["_trow"].notna()
T["verzoek"] = T["verzoek"].fillna("")
T["actie"] = T["actie"].fillna("")
T["has_req"] = T["verzoek"].str.strip() != ""
T["_trow"] = T["_trow"].astype("Int64")

ref_raw = loaded["closure_ref"].iloc[:, 0].dropna().astype(str)
ref_title_dropped = ref_raw.iloc[0].strip().lower().startswith("closure code")
ref_codes = ref_raw.iloc[1:] if ref_title_dropped else ref_raw
REF = set(ref_codes.str.replace("\u00a0", " ").str.strip())
SUPPLIERS = set(loaded["suppliers"]["Supplier ID"].dropna().astype(str).str.strip().str.lower())

# text-derived fields (first email)
print("Reading the first emails ...")
req = T.loc[T["has_req"], "verzoek"]
parts = req.map(clean_email)
forms = parts.map(lambda p: read_form(p["body"]))
T["form_stream"] = forms.map(lambda f: stream_from_form(f)[0])
T["form_rule"] = forms.map(lambda f: stream_from_form(f)[1])
hdr = req.map(lambda s: HEADER.match(s).group(1) if HEADER.match(s) else None)
T["log_time"] = pd.to_datetime(hdr, format="%d-%m-%Y %H:%M", errors="coerce")
all_items = req.str.findall(ITEM_RE).explode().dropna()
ZERO_CODE = all_items.value_counts().index[0] if len(all_items) else None
T["n_codes"] = 0
T.loc[req.index, "n_codes"] = req.map(
    lambda s: len({c for c in ITEM_RE.findall(s) if c != ZERO_CODE}) + len(set(RAW13.findall(s)))
)
print(f"  emails read ({time.time() - T0:.0f} s)")

# ======================================================================== rule engine
RESULTS, EXC, TICKET_MASKS = [], {}, {}
THR_TEXT = {
    99: "key, join or masking rule",
    95: "field or check the helper proposes or depends on",
    90: "other rule",
}


def status_of(kpi, thr):
    """PASS, WARN or FAIL for a KPI against its threshold (WARN = up to 5 points below)."""
    if kpi is None:
        return "NOT CHECKED"
    if kpi >= thr:
        return "PASS"
    if kpi >= thr - 5:
        return "WARN"
    return "FAIL"


def exc_frame(rows, file, column, problem, row_col="_row", extra=None):
    """rows: failing records. problem: str or Series aligned with rows."""
    if len(rows) == 0:
        return pd.DataFrame(columns=["file", "row_number", "call_number", "column", "problem"])
    out = pd.DataFrame(
        {
            "file": file,
            "row_number": rows[row_col].values if row_col in rows else "",
            "call_number": rows["_cn"].values if "_cn" in rows else "",
            "column": column,
            "problem": problem.values if isinstance(problem, pd.Series) else problem,
        }
    )
    if extra:
        for k, v in extra.items():
            out[k] = v.values if isinstance(v, pd.Series) else v
    return out


def to_row(rn):
    """A spreadsheet row number as an int, or None when there is none."""
    if rn is None or isinstance(rn, str):
        return None
    try:
        return None if pd.isna(rn) else int(rn)
    except (TypeError, ValueError):
        return None


def add(
    rid,
    dim,
    short,
    rule,
    file,
    thr,
    why,
    records,
    passed,
    exc=None,
    measures=None,
    ticket_mask=None,
):
    """Score one rule: KPI, status and the exception list, and store it in RESULTS."""
    records, passed = int(records), int(passed)
    kpi_exact = 100.0 * passed / records if records else None
    kpi = round(kpi_exact, 1) if records else None
    if kpi == 100.0 and passed < records:  # never show 100.0 when records failed
        kpi = 99.9
    if kpi == 0.0 and passed > 0:
        kpi = 0.1
    st = status_of(kpi, thr)
    examples = []
    if exc is not None and len(exc):
        for _, r in exc.head(5).iterrows():
            examples.append(
                {
                    "file": r["file"],
                    "row": to_row(r["row_number"]),
                    "column": r["column"],
                    "problem": r["problem"],
                }
            )
    RESULTS.append(
        {
            "id": rid,
            "dimension": dim,
            "short_name": short,
            "rule": rule,
            "file": file,
            "records_checked": records,
            "passed": passed,
            "failed": records - passed,
            "kpi_pct": kpi,
            "kpi_unrounded": round(kpi_exact, 3) if kpi_exact is not None else None,
            "threshold_pct": thr,
            "threshold_basis": THR_TEXT[thr],
            "status": st,
            "why_it_matters": why,
            "example_exceptions": examples,
            "measures": measures or {},
        }
    )
    if exc is not None:
        EXC[rid] = exc
    if ticket_mask is not None:
        TICKET_MASKS[rid] = ticket_mask


def mask_rule(
    rid,
    dim,
    short,
    rule,
    file,
    thr,
    why,
    frame,
    ok,
    column,
    problem,
    row_col="_row",
    measures=None,
    trend=True,
    extra=None,
):
    """Rule defined by a boolean pass mask over a frame of records (tickets or rows)."""
    ok = ok.astype(bool)
    bad = frame[~ok]
    prob = problem[~ok] if isinstance(problem, pd.Series) else problem
    ext = {k: (v[~ok] if isinstance(v, pd.Series) else v) for k, v in (extra or {}).items()}
    exc = exc_frame(bad, file, column, prob, row_col=row_col, extra=ext)
    add(
        rid,
        dim,
        short,
        rule,
        file,
        thr,
        why,
        len(frame),
        int(ok.sum()),
        exc,
        measures,
        ok if trend else None,
    )


# ======================================================================== AVAILABILITY
av_ok = pd.Series([a["present"] and a["readable"] and a["columns_ok"] for a in avail])
av_exc = pd.DataFrame(
    [
        {
            "file": a["file"],
            "row_number": "",
            "call_number": "",
            "column": "(file)",
            "problem": (
                "missing"
                if not a["present"]
                else "not readable"
                if not a["readable"]
                else "expected columns missing"
            ),
        }
        for a, ok in zip(avail, av_ok, strict=False)
        if not ok
    ]
)
add(
    "AV-01",
    "Availability",
    "Expected files present and readable",
    "Every expected file (3 ticket exports, the text file, 2 reference lists, the one-day sample) is present, "
    "opens without error and has the expected columns.",
    "all 7 files",
    99,
    "A missing or unreadable file stops the pipeline or silently drops a source.",
    len(avail),
    int(av_ok.sum()),
    av_exc,
    {"rows_per_file": {a["file"]: a["rows"] for a in avail}},
)

mask_rule(
    "AV-02",
    "Availability",
    "Tickets with a text row",
    "Each unique ticket in the main file has a row in the Request and Action text file.",
    f"{FN['tickets_main']} + {FN['text']}",
    99,
    "Field proposals, history and message drafts all need the email text of the ticket.",
    T,
    T["has_text"],
    "Call Number",
    "no text row for this ticket",
)

# ======================================================================== COMPLETENESS
co_specs = [
    (
        "CO-01",
        "Call Number",
        "Call Number",
        99,
        "The Call Number is the only reliable key that links every source.",
    ),
    (
        "CO-02",
        "Date/time of creation",
        "Creation date",
        95,
        "The creation time drives history windows, trends and replay order.",
    ),
    (
        "CO-03",
        "Category",
        "Category",
        95,
        "Category is a field the helper proposes and is scored against.",
    ),
    (
        "CO-04",
        "Subcategory",
        "Subcategory",
        95,
        "Subcategory decides which template applies and is a proposed field.",
    ),
    (
        "CO-05",
        "Call Type",
        "Call Type",
        95,
        "Call Type (LVB or Own) decides the template set and the supplier check.",
    ),
    (
        "CO-06",
        "Operator Group",
        "Operator Group",
        95,
        "Operator Group is the warehouse site, a proposed field and a view in Tableau.",
    ),
    (
        "CO-07",
        "Suppliers.SupplierID",
        "Supplier ID",
        95,
        "The supplier number is needed for the supplier check and to narrow product history.",
    ),
    (
        "CO-09",
        "Site (Caller)",
        "Site (Caller)",
        90,
        "Site (Caller) came back on 5 Oct; it is the caller's office, not the warehouse, so it is low priority.",
    ),
    (
        "CO-10",
        "Status",
        "Status",
        95,
        "Status tells open from completed tickets, which other rules depend on.",
    ),
]
for rid, col, short, thr, why in co_specs:
    mask_rule(
        rid,
        "Completeness",
        f"{short} filled",
        f"{col} is filled (not empty) on each unique ticket.",
        FN["tickets_main"],
        thr,
        why,
        T,
        filled(T[col]),
        col,
        "empty",
    )

placeholder = None
sid_counts = T["sid"].dropna().value_counts()
if len(sid_counts) and sid_counts.iloc[0] / sid_counts.sum() > 0.05:
    placeholder = sid_counts.index[0]
not_ph = (T["sid"] != placeholder) if placeholder is not None else pd.Series(True, index=T.index)
co8_ok = T["sid"].notna() & not_ph
co8_prob = pd.Series(
    np.where(
        T["sid"].isna(),
        "empty",
        "generic placeholder supplier (shape " + T["sid"].fillna("").map(shape) + ")",
    ),
    index=T.index,
)
is_ph = (T["sid"] == placeholder) if placeholder is not None else pd.Series(False, index=T.index)
short_id = T["sid"].fillna("").str.fullmatch(r"\d{1,3}")
# the 28 Sep CSV had a supplier NAME column; check what the placeholder tickets carried there
csv28_sup = loaded["tickets_0928"].copy()
csv28_sup["_cn"] = csv28_sup["Call Number"].astype(str).str.strip()
csv28_sup = csv28_sup.drop_duplicates(subset=["_cn"])
ph_cn = set(T.loc[is_ph, "_cn"])
csv_ph = csv28_sup.loc[csv28_sup["_cn"].isin(ph_cn), "Supplier"].astype(str).str.strip()
csv_ph_top = csv_ph.value_counts()
csv_all_top = csv28_sup["Supplier"].astype(str).str.strip().value_counts()
co8_meas = {
    "placeholder_found": placeholder is not None,
    "tickets_with_placeholder": int(is_ph.sum()),
    "tickets_with_an_id": int(T["sid"].notna().sum()),
    "placeholder_pct_of_tickets_with_an_id": round(100.0 * is_ph.sum() / T["sid"].notna().sum(), 1),
    "tickets_with_next_most_common_id": int(sid_counts.iloc[1]) if len(sid_counts) > 1 else 0,
    "placeholder_lvb": int((is_ph & (T["Call Type"] == "LVB")).sum()),
    "placeholder_own": int((is_ph & (T["Call Type"] == "Own")).sum()),
}
for stream in ("LVB", "Own"):
    st_m = T["Call Type"] == stream
    co8_meas[f"tickets_{stream.lower()}"] = int(st_m.sum())
    co8_meas[f"pass_{stream.lower()}"] = int((co8_ok & st_m).sum())
    co8_meas[f"pass_pct_{stream.lower()}"] = round(100.0 * (co8_ok & st_m).sum() / st_m.sum(), 1)
    co8_meas[f"placeholder_pct_{stream.lower()}"] = round(
        100.0 * (is_ph & st_m).sum() / st_m.sum(), 1
    )
co8_meas.update(
    {
        "tickets_with_1_to_3_digit_id_counted_as_real": int((short_id & co8_ok).sum()),
        "distinct_1_to_3_digit_ids": int(T.loc[short_id, "sid"].nunique()),
        "csv_28_sep_distinct_supplier_values_on_placeholder_tickets": int(len(csv_ph_top)),
        "csv_28_sep_placeholder_tickets_found": int(len(csv_ph)),
        "csv_28_sep_that_value_is_the_most_common_supplier_value": bool(
            len(csv_ph_top) and len(csv_all_top) and csv_ph_top.index[0] == csv_all_top.index[0]
        ),
        "csv_28_sep_tickets_with_that_value": int(csv_all_top.iloc[0]) if len(csv_all_top) else 0,
        "csv_28_sep_shape_of_that_value": shape(csv_ph_top.index[0], 24)
        if len(csv_ph_top)
        else None,
    }
)
mask_rule(
    "CO-08",
    "Completeness",
    "Supplier ID real, not placeholder",
    "Supplier ID is filled and is not the one generic placeholder that covers many tickets "
    "(the most frequent ID, above 5 percent of filled tickets).",
    FN["tickets_main"],
    95,
    "A placeholder supplier counts as unknown, so the supplier check and the history match cannot use it.",
    T,
    co8_ok,
    "Suppliers.SupplierID",
    co8_prob,
    measures=co8_meas,
)

C = T[T["is_completed"]]
mask_rule(
    "CO-11",
    "Completeness",
    "Closure Code filled (completed)",
    "Closure Code is filled on every completed ticket (status Afgemeld or Gereed gemeld).",
    FN["tickets_main"],
    95,
    "The closure code is the only recorded result or origin signal per ticket.",
    C,
    filled(C["Closure Code"]),
    "Closure Code",
    "completed ticket without a closure code",
)
mask_rule(
    "CO-12",
    "Completeness",
    "Completion Date filled (completed)",
    "Completion Date is filled on every completed ticket (status Afgemeld or Gereed gemeld).",
    FN["tickets_main"],
    95,
    "Lead time, on-time share and workload need the completion date.",
    C,
    C["completed"].notna(),
    "Completion Date",
    "completed ticket without a completion date",
)
mask_rule(
    "CO-13",
    "Completeness",
    "Request text not empty",
    "The first email (verzoek) of each unique ticket is in the text file and not empty.",
    FN["text"],
    95,
    "The first email is the input for every field proposal and the template check.",
    T,
    T["has_req"],
    "verzoek",
    "request text missing or empty",
    row_col="_trow",
)
mask_rule(
    "CO-14",
    "Completeness",
    "Conversation not empty",
    "The conversation trail (actie) of each unique ticket is in the text file and not empty.",
    FN["text"],
    90,
    "The conversation holds the warehouse answer, the result and the waiting time.",
    T,
    T["has_text"] & (T["actie"].str.strip() != ""),
    "actie",
    "conversation missing or empty",
    row_col="_trow",
)

# ======================================================================== UNIQUENESS
raw["_cn"] = raw["Call Number"].astype(str).str.strip()
dup_first = raw["_cn"].duplicated(keep="first")
cn_multi = raw["_cn"][raw["_cn"].duplicated(keep=False)].nunique()
identical_dups = int(raw.duplicated(subset=data_cols, keep="first").sum())
mask_rule(
    "UN-01",
    "Uniqueness",
    "Call Number unique (main file)",
    "Each Call Number appears on one row of the main ticket file (a later copy of the same Call Number fails).",
    FN["tickets_main"],
    99,
    "Duplicate rows double count tickets in every volume and KPI.",
    raw,
    ~dup_first,
    "Call Number",
    "Call Number repeated on an earlier row",
    measures={
        "raw_rows": int(len(raw)),
        "unique_tickets_after_drop_duplicates": int(len(U)),
        "call_numbers_on_more_than_one_row": int(cn_multi),
        "extra_rows_fully_identical": identical_dups,
        "call_number_unique_after_drop_duplicates": bool(U["_cn"].is_unique),
    },
    trend=False,
)

tx["_cn"] = tx["_key"]
un2_ok = tx["_valid_key"] & ~tx["_key"].duplicated(keep="first")
un2_prob = pd.Series(
    np.where(
        ~tx["_valid_key"],
        "row without a valid Call Number (key shape "
        + tx["_key"].map(lambda s: shape(s, 10))
        + ")",
        "Call Number repeated",
    ),
    index=tx.index,
)
mask_rule(
    "UN-02",
    "Uniqueness",
    "Call Number unique (text file)",
    "Each row of the text file has its own valid Call Number (no repeats, no junk rows).",
    FN["text"],
    99,
    "Junk or repeated rows break the one-to-one join between ticket and text.",
    tx,
    un2_ok,
    "naam",
    un2_prob,
    measures={
        "rows": int(len(tx)),
        "junk_rows": int((~tx["_valid_key"]).sum()),
        "repeated_keys": int((tx["_valid_key"] & tx["_key"].duplicated(keep="first")).sum()),
    },
    trend=False,
)

R = T[T["has_req"]].copy()
R["norm"] = R["verzoek"].map(
    lambda s: re.sub(r"\s+", " ", HEADER.sub("", s, count=1)).strip().lower()
)
R = R.sort_values("created")
R["prev_created"] = R.groupby("norm")["created"].shift(1)
R["prev_cn"] = R.groupby("norm")["_cn"].shift(1)
R["gap_h"] = (R["created"] - R["prev_created"]).dt.total_seconds() / 3600
R["is_dup"] = (
    (R["norm"].str.len() >= DUP_MIN_LEN) & R["gap_h"].notna() & (R["gap_h"] <= DUP_WINDOW_H)
)
R = R.loc[T.index[T["has_req"]]]
dup_groups = R.loc[R["is_dup"], "norm"].nunique()
mask_rule(
    "UN-03",
    "Uniqueness",
    "No possible duplicate ticket",
    f"A ticket fails when its first email (header line removed, lower case, spaces collapsed, at least "
    f"{DUP_MIN_LEN} characters) is identical to the first email of an earlier ticket created at most "
    f"{DUP_WINDOW_H} hours before.",
    FN["text"] + " + " + FN["tickets_main"],
    95,
    "The same email logged twice makes two tickets for one request, so volumes and handling time are inflated.",
    R,
    ~R["is_dup"],
    "verzoek",
    "same first email as an earlier ticket created "
    + (R["gap_h"] * 60).round(0).astype(str)
    + " min before",
    row_col="_trow",
    extra={"related_call_number": R["prev_cn"]},
    measures={
        "groups_with_a_possible_duplicate": int(dup_groups),
        "requests_shorter_than_min_length_not_checked": int(
            (R["norm"].str.len() < DUP_MIN_LEN).sum()
        ),
    },
)

# ======================================================================== VALIDITY
va1_ok = T["_cn"].map(lambda s: bool(CN_RE.fullmatch(s)))
mask_rule(
    "VA-01",
    "Validity",
    "Call Number shape",
    "Call Number is the letter M followed by 4 digits, a space and 4 digits (shape a9999 9999).",
    FN["tickets_main"],
    99,
    "A wrong key shape breaks every join and lookup.",
    T,
    va1_ok,
    "Call Number",
    "shape " + T["_cn"].map(lambda s: shape(s, 12)) + " instead of a9999 9999",
)

K = T[filled(T["Closure Code"])].copy()
K["code_n"] = K["Closure Code"].astype(str).str.replace("\u00a0", " ").str.strip()
K["ref_date"] = K["completed"].fillna(EXPORT_DATE)
K["current"] = K["ref_date"] >= SWITCH
K["in_ref"] = K["code_n"].isin(REF)
K["old_shape"] = K["code_n"].map(lambda s: bool(OLD_CODE_RE.match(s + " ")))
va2_ok = np.where(K["current"], K["in_ref"], K["old_shape"] | K["in_ref"])
va2_prob = pd.Series(
    np.where(
        K["current"],
        "code not in the 34-code reference although completed from 4 Feb 2025 (shape "
        + K["code_n"].map(lambda s: shape(s, 12))
        + ")",
        "code completed before 4 Feb 2025 is neither an old numbered code nor in the reference",
    ),
    index=K.index,
)
mask_rule(
    "VA-02",
    "Validity",
    "Closure Code valid for its period",
    "Tickets completed from 4 Feb 2025 (or still open) carry one of the 34 current closure codes; tickets "
    "completed before carry an old numbered code (shape 9.9.9 text). Non-breaking spaces are normalised first.",
    FN["tickets_main"] + " + " + FN["closure_ref"],
    95,
    "Closure codes are the starting label lists for result and origin; an unknown code cannot be grouped.",
    K,
    pd.Series(va2_ok, index=K.index),
    "Closure Code",
    va2_prob,
    measures={
        "codes_with_non_breaking_space": int(
            K["Closure Code"].astype(str).str.contains("\u00a0").sum()
        ),
        "tickets_with_non_breaking_space_in_code": int(
            K["Closure Code"].astype(str).str.contains("\u00a0").sum()
        ),
        "distinct_codes_with_non_breaking_space_on_tickets": int(
            K.loc[K["Closure Code"].astype(str).str.contains("\u00a0"), "Closure Code"].nunique()
        ),
        "reference_codes_with_non_breaking_space": int(ref_codes.str.contains("\u00a0").sum()),
        "ticket_codes_with_non_breaking_space_written_the_same_in_reference": int(
            len(
                set(
                    K.loc[K["Closure Code"].astype(str).str.contains("\u00a0"), "Closure Code"]
                    .astype(str)
                    .str.strip()
                )
                & set(ref_codes.str.strip())
            )
        ),
        "failed_old_code_created_before_switch_completed_from_switch": int(
            (~va2_ok & K["old_shape"] & (K["created"] < SWITCH) & K["current"]).sum()
        ),
        "failed_code_in_neither_list": int((~va2_ok & ~K["old_shape"] & ~K["in_ref"]).sum()),
        "completed_before_switch": int((~K["current"]).sum()),
        "old_numbered_codes_completed_from_switch": int((K["current"] & K["old_shape"]).sum()),
        "reference_codes_on_tickets_created_before_switch": int(
            (K["in_ref"] & (K["created"] < SWITCH)).sum()
        ),
    },
)

S = T[T["sid"].notna()]
va3_ok = S["sid"].map(lambda s: bool(SUP_RE.fullmatch(s)))
mask_rule(
    "VA-03",
    "Validity",
    "Supplier ID shape",
    "Supplier ID is digits only, or digits followed by -r (case-insensitive).",
    FN["tickets_main"],
    95,
    "Only well-formed supplier numbers can be matched to the supplier list and the stream.",
    S,
    va3_ok,
    "Suppliers.SupplierID",
    "shape " + S["sid"].map(lambda s: shape(s, 14)) + " is not 9+ or 9+-a",
    measures={
        "suffix_lowercase_r": int(S["sid"].str.endswith("-r").sum()),
        "suffix_uppercase_R": int(S["sid"].str.endswith("-R").sum()),
    },
)

date_cols = ["Date/time of creation", "Completion Date", "Closure Date"]
upper = EXPORT_DATE + pd.Timedelta(days=1)
dparts, va4_ticket = [], pd.Series(True, index=T.index)
for col in date_cols:
    present = filled(T[col])
    parsed = pd.to_datetime(T[col], errors="coerce")
    ok = parsed.notna() & (parsed >= PERIOD_START) & (parsed < upper)
    prob = pd.Series(
        np.where(
            parsed.isna(),
            "does not parse as a date",
            np.where(parsed < PERIOD_START, "date before 1 Jan 2025", "date after the export date"),
        ),
        index=T.index,
    )
    sub = T[present]
    dparts.append((sub, ok[present], col, prob[present]))
    va4_ticket &= ~present | ok
va4_records = sum(len(s) for s, _, _, _ in dparts)
va4_passed = sum(int(o.sum()) for _, o, _, _ in dparts)
va4_exc = pd.concat(
    [exc_frame(s[~o], FN["tickets_main"], c, p[~o]) for s, o, c, p in dparts], ignore_index=True
)
add(
    "VA-04",
    "Validity",
    "Dates parse and in range",
    "Every filled date cell (creation, completion, closure) parses as a date between 1 Jan 2025 and the export "
    f"date ({EXPORT_LABEL}).",
    FN["tickets_main"],
    95,
    "Dates outside the export period point to typing or export errors and break trends.",
    va4_records,
    va4_passed,
    va4_exc,
    {
        "date_cells_checked_per_column": {c: int(len(s)) for s, _, c, _ in dparts},
        "target_date_not_checked": True,
    },
    va4_ticket,
)

Rq = T[T["has_req"]]
raw13_req = Rq["verzoek"].map(lambda s: len(RAW13.findall(s)))
raw13_act = T.loc[T["has_text"], "actie"].map(lambda s: len(RAW13.findall(s)))
raw13_list = Rq["verzoek"].map(RAW13.findall)
raw13_flat = raw13_list.explode().dropna()
raw13_check = raw13_flat.map(ean13_ok)
raw13_bsku = raw13_flat.str.startswith("29500")
req_real_ean = raw13_list.map(lambda xs: any(ean13_ok(x) and not x.startswith("29500") for x in xs))
mask_rule(
    "VA-05",
    "Validity",
    "No raw 13-digit number in request",
    "The request text (verzoek) holds no raw 13-digit number (an EAN or bSKU that was not turned into an ITEM token).",
    FN["text"],
    99,
    "Raw product numbers were meant to be masked; they must be masked before any model or person outside the team sees the text.",
    Rq,
    raw13_req == 0,
    "verzoek",
    raw13_req.astype(str) + " raw 13-digit number(s) left in the text",
    row_col="_trow",
    measures={
        "raw_13_digit_numbers_in_requests": int(raw13_req.sum()),
        "of_these_passing_the_ean13_check_digit": int(raw13_check.sum()),
        "of_these_starting_29500_bol_sku": int(raw13_bsku.sum()),
        "requests_with_a_number_passing_the_check_that_is_not_a_bol_sku": int(req_real_ean.sum()),
        "conversations_with_raw_13_digit": int((raw13_act > 0).sum()),
        "raw_13_digit_numbers_in_conversations": int(raw13_act.sum()),
        "tickets_with_raw_13_digit_in_request_or_conversation": int(
            (
                (T["verzoek"].map(lambda s: bool(RAW13.search(s))))
                | (T["actie"].map(lambda s: bool(RAW13.search(s))))
            ).sum()
        ),
    },
)


def raw_emails(text, mask_domain):
    """Count email addresses in a text that were NOT masked by CEVA."""
    out = 0
    for m in EMAIL.findall(text):
        local, _, domain = m.partition("@")
        if MASKED_LOCAL.fullmatch(local) and domain.lower() == mask_domain:
            continue
        out += 1
    return out


dom_counts = (
    pd.concat([Rq["verzoek"], T.loc[T["has_text"], "actie"]])
    .str.findall(EMAIL)
    .explode()
    .dropna()
    .str.split("@")
    .str[1]
    .str.lower()
    .value_counts()
)
MASK_DOMAIN = dom_counts.index[0] if len(dom_counts) else ""
em_req = Rq["verzoek"].map(lambda s: raw_emails(s, MASK_DOMAIN))
em_act = T.loc[T["has_text"], "actie"].map(lambda s: raw_emails(s, MASK_DOMAIN))
AT_TOKEN = re.compile(r"\S*@\S*")


def loose_at(text):
    """Strings with an @ that the strict email pattern does not match (shapes only, runs collapsed)."""
    out = []
    for tok in AT_TOKEN.findall(text):
        if EMAIL.search(tok):
            continue
        sh = re.sub(r"9+", "9", re.sub(r"a+", "a", shape(tok.strip(".,;:()<>[]\"'"), 60)))
        out.append(sh.replace("@", "[at]"))  # keeps the JSON privacy scan meaningful
    return out


loose_req = Rq["verzoek"].map(loose_at).explode().dropna()
loose_act = T.loc[T["has_text"], "actie"].map(loose_at).explode().dropna()
WORD_AT = re.compile(
    r"[A-Za-z0-9._%+\-]*[A-Za-z0-9]@[A-Za-z0-9][A-Za-z0-9\-]*(?:\.[A-Za-z0-9\-]+)*"
)


def word_at_word(text):
    """Text on both sides of an @ but not an address the strict pattern finds (for example no domain ending)."""
    return sum(1 for m in WORD_AT.finditer(text) if not EMAIL.search(m.group(0)))


wa_req = Rq["verzoek"].map(word_at_word)
wa_act = T.loc[T["has_text"], "actie"].map(word_at_word)
strict_req = int(Rq["verzoek"].map(lambda s: len(EMAIL.findall(s))).sum())
strict_act = int(T.loc[T["has_text"], "actie"].map(lambda s: len(EMAIL.findall(s))).sum())
mask_rule(
    "VA-06",
    "Validity",
    "No raw email address in request",
    "The request text holds no email address other than the masked token addresses (token_999@ the masking domain).",
    FN["text"],
    99,
    "A real email address identifies a person and must be masked before use.",
    Rq,
    em_req == 0,
    "verzoek",
    em_req.astype(str) + " unmasked email address(es) (shape a@a.a)",
    row_col="_trow",
    measures={
        "unmasked_emails_in_requests": int(em_req.sum()),
        "conversations_with_unmasked_email": int((em_act > 0).sum()),
        "unmasked_emails_in_conversations": int(em_act.sum()),
        "addresses_matching_the_pattern_in_requests": strict_req,
        "addresses_matching_the_pattern_in_conversations": strict_act,
        "text_at_text_strings_not_matching_the_pattern_in_requests": int(wa_req.sum()),
        "text_at_text_strings_not_matching_the_pattern_in_conversations": int(wa_act.sum()),
        "other_strings_with_an_at_sign_in_requests": int(len(loose_req)),
        "other_strings_with_an_at_sign_in_conversations": int(len(loose_act)),
        "other_at_strings_by_shape_requests": {
            str(k): int(v) for k, v in loose_req.value_counts().head(8).items()
        },
        "other_at_strings_by_shape_conversations": {
            str(k): int(v) for k, v in loose_act.value_counts().head(8).items()
        },
    },
)

# ======================================================================== CONSISTENCY
Cc = T[T["completed"].notna() & T["created"].notna()]
gap = (Cc["completed"] - Cc["created"]).dt.total_seconds() / 3600
mask_rule(
    "CS-01",
    "Consistency",
    "Completion not before creation",
    "Completion Date is not earlier than the creation date.",
    FN["tickets_main"],
    95,
    "A ticket completed before it was created gives a negative lead time.",
    Cc,
    gap >= 0,
    "Completion Date",
    "completion " + (-gap * 3600).round(0).astype(int).astype(str) + " s before creation",
    measures={
        "negative_gap_seconds_min": int(round(float((-gap[gap < 0] * 3600).min())))
        if (gap < 0).any()
        else None,
        "negative_gap_seconds_max": int(round(float((-gap[gap < 0] * 3600).max())))
        if (gap < 0).any()
        else None,
    },
)

cs2_ok = T["is_completed"] == T["completed"].notna()
cs2_prob = pd.Series(
    np.where(
        T["is_completed"],
        "completed status without a completion date",
        "open status but a completion date is filled",
    ),
    index=T.index,
)
mask_rule(
    "CS-02",
    "Consistency",
    "Status agrees with completion date",
    "Completed statuses (Afgemeld, Gereed gemeld) have a Completion Date and open statuses do not.",
    FN["tickets_main"],
    95,
    "Status and completion date must tell the same story for backlog and lead-time views.",
    T,
    cs2_ok,
    "Status",
    cs2_prob,
)

S3 = T[
    T["sid"].notna()
    & T["sid"].map(lambda s: bool(SUP_RE.fullmatch(s)) if isinstance(s, str) else False)
    & not_ph
]
s3_lvb = S3["sid"].str.lower().str.endswith("-r")
cs3_ok = s3_lvb == (S3["Call Type"] == "LVB")
S3_all = T[
    T["sid"].notna()
    & T["sid"].map(lambda s: bool(SUP_RE.fullmatch(s)) if isinstance(s, str) else False)
]
cs3_all_ok = S3_all["sid"].str.lower().str.endswith("-r") == (S3_all["Call Type"] == "LVB")
mask_rule(
    "CS-03",
    "Consistency",
    "Supplier ID shape agrees with Call Type",
    "A Supplier ID ending in -r goes with Call Type LVB and a plain number with Own (placeholder supplier excluded).",
    FN["tickets_main"],
    90,
    "Call Type is set by hand; a mismatch with the supplier number points to a wrong stream or a wrong supplier.",
    S3,
    cs3_ok,
    "Call Type",
    "supplier shape "
    + S3["sid"].map(lambda s: shape(s, 14))
    + pd.Series(
        np.where(
            s3_lvb, ", ending in -r (LVB), but Call Type ", ", a plain number (Own), but Call Type "
        ),
        index=S3.index,
    )
    + S3["Call Type"].astype(str),
    measures={
        "agree_including_placeholder": int(cs3_all_ok.sum()),
        "checked_including_placeholder": int(len(S3_all)),
    },
)

B = T[filled(T["Category"]) & filled(T["Subcategory"])]
dom_cat = B.groupby("Subcategory")["Category"].agg(lambda s: s.value_counts().index[0])
cs4_ok = B["Category"] == B["Subcategory"].map(dom_cat)
n_cat = B.groupby("Subcategory")["Category"].nunique()
n_multi = int((n_cat > 1).sum())
multi_subs = set(n_cat[n_cat > 1].index)
pre, post = B[B["created"] < SWITCH], B[B["created"] >= SWITCH]
subs_pre, subs_post = set(pre["Subcategory"]), set(post["Subcategory"])
only_pre = subs_pre - subs_post
jan = B[B["month"] == pd.Period("2025-01", freq="M")]
jan_ncat = jan.groupby("Subcategory")["Category"].nunique()
cs4_meas = {
    "subcategories": int(B["Subcategory"].nunique()),
    "subcategories_under_more_than_one_category": n_multi,
    "subcategories_used_before_switch": len(subs_pre),
    "subcategories_used_from_switch": len(subs_post),
    "subcategories_only_before_switch": len(only_pre),
    "subcategories_only_from_switch": len(subs_post - subs_pre),
    "only_before_switch_starting_with_a_number": sum(
        1 for s in only_pre if re.match(r"\s*\d", str(s))
    ),
    "tickets_before_switch_with_a_subcategory_used_only_before": int(
        pre["Subcategory"].isin(only_pre).sum()
    ),
    "tickets_before_switch_with_an_old_numbered_subcategory": int(
        pre["Subcategory"].isin({s for s in only_pre if re.match(r"\s*\d", str(s))}).sum()
    ),
    "tickets_from_switch_with_a_subcategory_used_only_before": int(
        post["Subcategory"].isin(only_pre).sum()
    ),
    "multi_category_subcategories_used_from_switch": len(multi_subs & subs_post),
    "multi_category_subcategories_used_only_before_switch": len(multi_subs & only_pre),
    "january_2025_subcategories_in_use": int(jan["Subcategory"].nunique()),
    "january_2025_subcategories_under_more_than_one_category": int((jan_ncat > 1).sum()),
    "january_2025_of_the_4_multi_category_subcategories_already_multi": len(
        set(jan_ncat[jan_ncat > 1].index) & multi_subs
    ),
    "january_2025_records": int(len(jan)),
    "january_2025_failed": int((~cs4_ok[jan.index]).sum()),
    "from_switch_records": int(len(post)),
    "from_switch_passed": int(cs4_ok[post.index].sum()),
    "from_switch_kpi": round(100.0 * cs4_ok[post.index].mean(), 1) if len(post) else None,
}
mask_rule(
    "CS-04",
    "Consistency",
    "Subcategory under one Category",
    "Each Subcategory sits under one Category: a ticket passes when its Category is the most common Category "
    "for its Subcategory.",
    FN["tickets_main"],
    95,
    "If one subcategory is filed under several categories, proposals and trends per category disagree.",
    B,
    cs4_ok,
    "Category",
    "Category is not the usual one for this Subcategory",
    measures=cs4_meas,
)

L = T[T["has_req"]]
lt_gap = (L["created"].dt.floor("min") - L["log_time"]).dt.total_seconds() / 60
cs5_ok = L["log_time"].notna() & (lt_gap.abs() <= 1)
cs5_prob = pd.Series(
    np.where(
        L["log_time"].isna(),
        "no log header (dd-mm-yyyy hh:mm NAME:) at the start of the request",
        "log time differs from creation time by " + (lt_gap / 60).round(2).astype(str) + " h",
    ),
    index=L.index,
)
mask_rule(
    "CS-05",
    "Consistency",
    "Request log time equals creation time",
    "The log header at the start of the request (dd-mm-yyyy hh:mm NAME:) equals the ticket creation time within 1 minute.",
    FN["text"] + " + " + FN["tickets_main"],
    95,
    "If the text and the ticket disagree on time, the replay order and waiting times are wrong.",
    L,
    cs5_ok,
    "verzoek",
    cs5_prob,
    row_col="_trow",
    measures={"no_header": int(L["log_time"].isna().sum())},
)

t2 = loaded["tickets_0210"].copy()
t2["_row"] = t2.index + 2
t2["_cn"] = t2["Call Number"].astype(str).str.strip()
t2u = t2.drop_duplicates(subset=[c for c in t2.columns if c not in ("_row",)])
cn5, cn2 = set(T["_cn"]), set(t2u["_cn"])
only5 = T[~T["_cn"].isin(cn2)]
only2 = t2u[~t2u["_cn"].isin(cn5)]
cs6_exc = pd.concat(
    [
        exc_frame(only5, FN["tickets_main"], "Call Number", "Call Number not in the 2 Oct file"),
        exc_frame(only2, FN["tickets_0210"], "Call Number", "Call Number not in the 5 Oct file"),
    ],
    ignore_index=True,
)
common_cols = [c for c in t2u.columns if c in U.columns and c not in ("_row", "_cn")]
m = U[common_cols + ["_cn"]].merge(t2u[common_cols + ["_cn"]], on="_cn", suffixes=("_5", "_2"))
diff_cells = {}
for c in common_cols:
    if c == "Call Number":
        continue
    a, b = m[c + "_5"].map(norm_val), m[c + "_2"].map(norm_val)
    diff_cells[c] = int((a != b).sum())
add(
    "CS-06",
    "Consistency",
    "2 Oct and 5 Oct files hold the same tickets",
    "The 2 Oct and 5 Oct ticket files hold the same Call Numbers (records = all unique Call Numbers in either file).",
    FN["tickets_0210"] + " + " + FN["tickets_main"],
    99,
    "Two deliveries of the same extract must agree, or results depend on which file was used.",
    len(cn5 | cn2),
    len(cn5 & cn2),
    cs6_exc,
    {
        "tickets_in_both": len(cn5 & cn2),
        "columns_shared_including_call_number": len(common_cols),
        "columns_compared": len(diff_cells),
        "cells_that_differ_on_common_columns": int(sum(diff_cells.values())),
        "columns_with_differences": [c for c, v in diff_cells.items() if v > 0],
        "columns_only_in_5_oct_file": [
            c for c in U.columns if c not in t2.columns and not c.startswith("_") and c in data_cols
        ],
    },
)

# ======================================================================== INTEGRITY
keys_t, keys_x = set(T["_key"]), set(tx["_key"])
txt_orphans = tx[~tx["_key"].isin(keys_t)]
in1_exc = pd.concat(
    [
        exc_frame(
            T[~T["has_text"]], FN["tickets_main"], "Call Number", "ticket without a text row"
        ),
        exc_frame(
            txt_orphans,
            FN["text"],
            "naam",
            "text row without a ticket (key shape "
            + txt_orphans["_key"].map(lambda s: shape(s, 10))
            + ")",
        ),
    ],
    ignore_index=True,
)
n_rec = int(len(T) + len(txt_orphans))
add(
    "IN-01",
    "Integrity",
    "Ticket and text join both ways",
    "Every unique ticket has a text row and every text row has a ticket (join on the stripped Call Number; "
    "records = tickets plus text rows without a ticket).",
    FN["tickets_main"] + " + " + FN["text"],
    99,
    "Orphans on either side mean lost text or text that cannot be tied to a ticket.",
    n_rec,
    int(T["has_text"].sum()),
    in1_exc,
    {
        "tickets_without_text": int((~T["has_text"]).sum()),
        "text_rows_without_ticket": int(len(txt_orphans)),
    },
    T["has_text"],
)

in2_ok = S["sid"].str.lower().isin(SUPPLIERS)
mask_rule(
    "IN-02",
    "Integrity",
    "Supplier ID in supplier list",
    "Each filled Supplier ID on a ticket is found in Suppliers.xlsx (stripped, case-insensitive).",
    FN["tickets_main"] + " + " + FN["suppliers"],
    99,
    "The supplier check (need 3) can only confirm a supplier that is on the list.",
    S,
    in2_ok,
    "Suppliers.SupplierID",
    "Supplier ID (shape " + S["sid"].map(lambda s: shape(s, 14)) + ") not in Suppliers.xlsx",
    measures={
        "distinct_ids_on_tickets": int(S["sid"].str.lower().nunique()),
        "distinct_ids_not_in_list": int(S.loc[~in2_ok, "sid"].str.lower().nunique()),
        "shapes_of_ids_not_in_list": sorted({shape(s, 14) for s in S.loc[~in2_ok, "sid"]}),
        "missing_ids_have_1_to_3_digits": bool(
            S.loc[~in2_ok, "sid"].str.fullmatch(r"\d{1,3}").all()
        )
        if (~in2_ok).any()
        else None,
        "tickets_with_extra_text_ids_found_in_list": int((~va3_ok & in2_ok).sum()),
        "distinct_extra_text_ids": int(S.loc[~va3_ok, "sid"].str.lower().nunique()),
        "supplier_list_rows": int(loaded["suppliers"]["Supplier ID"].notna().sum()),
        "supplier_list_unique": len(SUPPLIERS),
    },
)

mask_rule(
    "IN-03",
    "Integrity",
    "Closure Code in reference table",
    "Each filled Closure Code is found in the 34-code reference table (non-breaking spaces normalised).",
    FN["tickets_main"] + " + " + FN["closure_ref"],
    99,
    "A code outside the reference cannot be mapped to a result or origin group.",
    K,
    K["in_ref"],
    "Closure Code",
    pd.Series(
        np.where(
            K["old_shape"],
            "old numbered code, not in the current reference",
            "code not in the reference (shape " + K["code_n"].map(lambda s: shape(s, 12)) + ")",
        ),
        index=K.index,
    ),
    measures={
        "reference_codes": len(REF),
        "distinct_codes_used": int(K["code_n"].nunique()),
        "distinct_codes_not_in_reference": int(K.loc[~K["in_ref"], "code_n"].nunique()),
        "old_numbered_codes_not_in_reference": int(
            K.loc[~K["in_ref"] & K["old_shape"], "code_n"].nunique()
        ),
        "tickets_with_old_numbered_code": int((~K["in_ref"] & K["old_shape"]).sum()),
        "tickets_with_old_numbered_code_created_before_switch": int(
            (~K["in_ref"] & K["old_shape"] & (K["created"] < SWITCH)).sum()
        ),
        "codes_in_neither_list": int(K.loc[~K["in_ref"] & ~K["old_shape"], "code_n"].nunique()),
        "tickets_with_a_code_in_neither_list": int((~K["in_ref"] & ~K["old_shape"]).sum()),
    },
)

# ======================================================================== ACCURACY
smp = loaded["sample"].copy()
smp["_row"] = smp.index + 2
smp["_cn"] = smp["Call Number"].astype(str).str.strip()
AC_FIELDS = [
    "Category",
    "Subcategory",
    "Closure Code",
    "Call Type",
    "Operator Group",
    "Duration",
    "Brief Description (Details)",
    "External Number",
    "Date/time of creation",
]
TIME_FIELDS = ["Status", "Completion Date", "Closure Date"]
sm = smp.merge(
    U[[c for c in AC_FIELDS + TIME_FIELDS if c in U.columns] + ["_cn"]],
    on="_cn",
    how="inner",
    suffixes=("_s", "_m"),
)
ac_rows, per_field, per_time = [], {}, {}
for f in AC_FIELDS + TIME_FIELDS:
    if f not in smp.columns or f not in U.columns:
        continue
    a, b = sm[f + "_s"].map(norm_val), sm[f + "_m"].map(norm_val)
    eq = a == b
    if f in AC_FIELDS:
        per_field[f] = {"compared": int(len(eq)), "equal": int(eq.sum())}
        for _, r in sm[~eq].iterrows():
            ac_rows.append(
                {
                    "file": FN["sample"],
                    "row_number": int(r["_row"]),
                    "call_number": r["_cn"],
                    "column": f,
                    "problem": f"value differs from the main file (sample shape {shape(r[f + '_s'], 12)}, "
                    f"main shape {shape(r[f + '_m'], 12)})",
                }
            )
    else:
        per_time[f] = {"compared": int(len(eq)), "equal": int(eq.sum())}
ac_exc = pd.DataFrame(ac_rows, columns=["file", "row_number", "call_number", "column", "problem"])
add(
    "AC-01",
    "Accuracy",
    "Sample equals main file",
    "For tickets in both CEVA's one-day sample (14 Jul 2026) and the main file, each shared field has the same value "
    "(records = ticket x field pairs; fields: " + ", ".join(per_field) + ").",
    FN["sample"] + " + " + FN["tickets_main"],
    95,
    "The sample is CEVA's own extract; disagreement means one of the two exports changes values.",
    sum(v["compared"] for v in per_field.values()),
    sum(v["equal"] for v in per_field.values()),
    ac_exc,
    {
        "sample_tickets": int(len(smp)),
        "sample_tickets_in_main_file": int(sm["_cn"].nunique()),
        "per_field": per_field,
        "time_dependent_fields_not_in_kpi": per_time,
        "sample_tickets_completed_in_sample": int(
            smp["Status"].astype(str).str.strip().isin(COMPLETED).sum()
        ),
        "sample_closure_date_filled": int(filled(smp["Closure Date"]).sum()),
    },
)

A2 = T[T["form_stream"].notna()]
ac2_ok = A2["form_stream"] == A2["Call Type"]
TYPE_RE = re.compile(r"(?im)^[ \t*]*type\s*verzoek")
T["has_type_line"] = False
T.loc[Rq.index, "has_type_line"] = Rq["verzoek"].map(lambda s: bool(TYPE_RE.search(s)))
first_type = T.loc[T["has_type_line"], "created"].min()
ac2_month = []
for mth in pd.period_range("2025-01", "2026-09", freq="M"):
    nt = int((T["month"] == mth).sum())
    nc = int((A2["month"] == mth).sum())
    ac2_month.append(
        {
            "month": str(mth),
            "tickets": nt,
            "checked": nc,
            "checked_pct": round(100.0 * nc / nt, 1) if nt else None,
            "agree": int(ac2_ok[A2["month"] == mth].sum()),
        }
    )
pct_pre = [
    r["checked_pct"] for r in ac2_month if r["month"] <= "2025-11" and r["checked_pct"] is not None
]
pct_post = [
    r["checked_pct"] for r in ac2_month if r["month"] >= "2025-12" and r["checked_pct"] is not None
]
before_tl = (
    A2["created"] < first_type.normalize()
    if pd.notna(first_type)
    else pd.Series(True, index=A2.index)
)
dis = A2[~ac2_ok]
ac2_meas_extra = {
    "first_type_verzoek_line_created": first_type.strftime("%Y-%m-%d")
    if pd.notna(first_type)
    else None,
    "checked_before_first_type_line": int(before_tl.sum()),
    "agree_before_first_type_line": int(ac2_ok[before_tl].sum()),
    "agree_pct_before_first_type_line": round(100.0 * ac2_ok[before_tl].mean(), 1)
    if before_tl.any()
    else None,
    "checked_from_first_type_line": int((~before_tl).sum()),
    "agree_from_first_type_line": int(ac2_ok[~before_tl].sum()),
    "agree_pct_from_first_type_line": round(100.0 * ac2_ok[~before_tl].mean(), 1)
    if (~before_tl).any()
    else None,
    "checked_pct_per_month_jan_to_nov_2025_min_max": [min(pct_pre), max(pct_pre)]
    if pct_pre
    else None,
    "checked_pct_per_month_from_dec_2025_min_max": [min(pct_post), max(pct_post)]
    if pct_post
    else None,
    "disagreements_from_dec_2025": int((dis["created"] >= pd.Timestamp("2025-12-01")).sum()),
    "disagreements_by_call_type_and_form_rule": {
        f"Call Type {a} / {b}": int(v)
        for (a, b), v in dis.groupby(["Call Type", "form_rule"]).size().items()
    },
    "per_month": ac2_month,
}
mask_rule(
    "AC-02",
    "Accuracy",
    "Call Type agrees with the bol form",
    "Call Type (set by hand) equals the stream stated in the bol form of the first email "
    "(Owner BOL = Own, a Seller ID line = LVB, a Leverancier or Supplier ID line = Own), on tickets where the form states it.",
    FN["text"] + " + " + FN["tickets_main"],
    95,
    "Call Type picks the template set and the supplier check, so a wrong stream sends the agent down the wrong path.",
    A2,
    ac2_ok,
    "Call Type",
    "Call Type "
    + A2["Call Type"].astype(str)
    + " but the form says "
    + A2["form_stream"].astype(str)
    + " ("
    + A2["form_rule"].astype(str)
    + ")",
    measures={
        "tickets_where_form_states_stream": int(len(A2)),
        "by_form_rule": {str(k): int(v) for k, v in A2["form_rule"].value_counts().items()},
        "agree_by_form_rule": {
            str(k): int(v) for k, v in A2.loc[ac2_ok, "form_rule"].value_counts().items()
        },
        **ac2_meas_extra,
    },
)

# ======================================================================== REASONABLENESS
lead_h = (Cc["completed"] - Cc["created"]).dt.total_seconds() / 3600
re1_ok = (lead_h >= 0) & (lead_h <= MAX_LEAD_DAYS * 24)
mask_rule(
    "RE-01",
    "Reasonableness",
    "Lead time 0 to 90 days",
    f"Hours from creation to completion are not negative and not above {MAX_LEAD_DAYS} days.",
    FN["tickets_main"],
    90,
    "Extreme lead times distort averages and point to tickets reopened or left open.",
    Cc,
    re1_ok,
    "Completion Date",
    pd.Series(
        np.where(
            lead_h < 0,
            "negative lead time",
            "lead time " + (lead_h / 24).round(1).astype(str) + " days",
        ),
        index=Cc.index,
    ),
    measures={
        "median_hours": round(float(lead_h.median()), 1),
        "p95_hours": round(float(lead_h.quantile(0.95)), 1),
        "negative": int((lead_h < 0).sum()),
        "above_90_days": int((lead_h > MAX_LEAD_DAYS * 24).sum()),
    },
)

day = T["created"].dt.normalize()
days = pd.date_range(day.min(), day.max(), freq="D")
HOLI = dutch_holidays(range(days.min().year, days.max().year + 1))
per_day = day.value_counts().reindex(days, fill_value=0)
wd = pd.Series(days.dayofweek, index=days)
mu, sd = per_day.groupby(wd).transform("mean"), per_day.groupby(wd).transform("std")
z = (per_day - mu) / sd.replace(0, np.nan)
re2_ok = ~(z.abs() > 3)
DY = pd.DataFrame({"_row": "", "_cn": "", "n": per_day, "mu": mu, "z": z}, index=days)
re2_prob = (
    pd.Series(days.strftime("%a"), index=days)
    + " in "
    + pd.Series(days.strftime("%Y-%m"), index=days)
    + ": "
    + DY["n"].astype(str)
    + " tickets vs weekday mean "
    + DY["mu"].round(1).astype(str)
    + " (z = "
    + DY["z"].round(1).astype(str)
    + ")"
)
mask_rule(
    "RE-02",
    "Reasonableness",
    "Tickets per day within 3 SD",
    "The number of tickets created per calendar day is within 3 standard deviations of the mean for that weekday.",
    FN["tickets_main"],
    90,
    "Outlier days point to missing extracts, bulk imports or holidays that skew trends.",
    DY,
    re2_ok,
    "Date/time of creation",
    re2_prob,
    trend=False,
    extra={"day": pd.Series(days.strftime("%Y-%m-%d"), index=days)},
    measures={
        "days_checked": int(len(days)),
        "high_days": int((z > 3).sum()),
        "low_days": int((z < -3).sum()),
        "days_with_zero_tickets": int((per_day == 0).sum()),
        "outlier_days": [
            {
                "day": d.strftime("%Y-%m-%d"),
                "weekday": d.strftime("%a"),
                "tickets": int(per_day[d]),
                "weekday_mean": round(float(mu[d]), 1),
                "z": round(float(z[d]), 1),
                "dutch_public_holiday": HOLI.get(d),
            }
            for d in days[(z.abs() > 3).values]
        ],
        "weekdays_with_zero_tickets": int(((per_day == 0) & (wd < 5)).sum()),
        "weekdays_with_zero_tickets_that_are_dutch_public_holidays": int(
            sum(1 for d in days[((per_day == 0) & (wd < 5)).values] if d in HOLI)
        ),
        "weekdays_with_zero_tickets_inside_the_band": int(
            ((per_day == 0) & (wd < 5) & ~(z.abs() > 3)).sum()
        ),
        "weekdays_with_zero_tickets_inside_the_band_that_are_holidays": int(
            sum(1 for d in days[((per_day == 0) & (wd < 5) & ~(z.abs() > 3)).values] if d in HOLI)
        ),
    },
)

P = T[T["n_codes"] > 0]
mask_rule(
    "RE-03",
    "Reasonableness",
    "At most 28 product codes per request",
    f"A request names at most {MAX_CODES} distinct product codes (ITEM tokens without the zero token, plus raw "
    f"13-digit numbers); {MAX_CODES} is the highest count in the one-day sample.",
    FN["text"],
    90,
    "Very long product lists are hard to check and may be pasted reports rather than one request.",
    P,
    P["n_codes"] <= MAX_CODES,
    "verzoek",
    P["n_codes"].astype(str) + " distinct product codes",
    row_col="_trow",
    measures={
        "requests_with_codes": int(len(P)),
        "median_codes": float(P["n_codes"].median()),
        "p99_codes": float(P["n_codes"].quantile(0.99)),
        "max_codes": int(P["n_codes"].max()),
        "zero_token_found": ZERO_CODE is not None,
    },
)

# ======================================================================== TIMELINESS
newest = T["created"].max()
win = pd.date_range(
    EXPORT_DATE - pd.Timedelta(days=30), EXPORT_DATE - pd.Timedelta(days=1), freq="D"
)
win = win[win.dayofweek < 5]
has_t = pd.Series([bool((day == d).any()) for d in win], index=win)
TW = pd.DataFrame({"_row": "", "_cn": ""}, index=win)
csv28 = loaded["tickets_0928"]
csv_created = pd.to_datetime(csv28["Date/time of creation"], errors="coerce")
csv_cn = csv28["Call Number"].astype(str).str.strip()
csv_extra = int((~csv_cn.isin(cn5)).sum())
extra_created = csv_created[~csv_cn.isin(cn5)]
mask_rule(
    "TI-01",
    "Timeliness",
    "Weekdays covered before delivery",
    f"Each weekday in the 30 days before the delivery of the main file ({EXPORT_LABEL}) has at least one ticket in the file.",
    FN["tickets_main"],
    95,
    "A gap at the end of the extract means the newest tickets, the ones the helper must serve, are missing.",
    TW,
    has_t,
    "Date/time of creation",
    pd.Series(win.strftime("%a"), index=win)
    + " "
    + pd.Series(win.strftime("%Y-%m"), index=win)
    + ": no tickets in the extract",
    trend=False,
    extra={"day": pd.Series(win.strftime("%Y-%m-%d"), index=win)},
    measures={
        "days_newest_ticket_to_5_oct_delivery": int((EXPORT_DATE - newest.normalize()).days),
        "days_newest_ticket_to_2_oct_delivery": int((EXPORT_0210 - newest.normalize()).days),
        "days_newest_ticket_in_28_sep_csv_to_its_delivery": int(
            (pd.Timestamp("2026-09-28") - csv_created.max().normalize()).days
        )
        if csv_created.notna().any()
        else None,
        "newest_ticket_created": newest.strftime("%Y-%m-%d"),
        "tickets_in_28_sep_csv_not_in_main_file": csv_extra,
        "unique_call_numbers_in_28_sep_csv_not_in_main_file": int(
            csv_cn[~csv_cn.isin(cn5)].nunique()
        ),
        "of_these_not_in_2_oct_file_either": int(
            csv_cn[~csv_cn.isin(cn5) & ~csv_cn.isin(cn2)].nunique()
        ),
        "their_creation_days": sorted(
            extra_created.dt.strftime("%Y-%m-%d").dropna().unique().tolist()
        ),
        "their_first_creation_time": extra_created.min().strftime("%H:%M")
        if extra_created.notna().any()
        else None,
        "their_last_creation_time": extra_created.max().strftime("%H:%M")
        if extra_created.notna().any()
        else None,
        "main_file_tickets_missing_from_28_sep_csv": int((~T["_cn"].isin(set(csv_cn))).sum()),
    },
)

mask_rule(
    "TI-02",
    "Timeliness",
    "Tickets completed at export",
    "The ticket is completed (Afgemeld or Gereed gemeld) at export time; open tickets cannot have complete closure fields yet.",
    FN["tickets_main"],
    90,
    "Open tickets have no result yet, so they must be left out of result and lead-time KPIs.",
    T,
    T["is_completed"],
    "Status",
    "ticket still open at export (status shape " + T["status"].map(lambda s: shape(s, 14)) + ")",
    measures={"open_tickets": int((~T["is_completed"]).sum())},
)

# ======================================================================== summary, trends, notes
print(f"Rules done ({time.time() - T0:.0f} s)")
RESULTS.sort(key=lambda r: (DIMENSIONS.index(r["dimension"]), r["id"]))
dim_exact = {}
for d in DIMENSIONS:  # scores use the unrounded KPIs; they are rounded only for display
    k = [
        r["kpi_unrounded"]
        for r in RESULTS
        if r["dimension"] == d and r["kpi_unrounded"] is not None
    ]
    if k:
        dim_exact[d] = float(np.mean(k))
dim_scores = {d: round(v, 1) for d, v in dim_exact.items()}
for d in dim_scores:  # like a rule KPI, a dimension with any failed record never shows 100.0
    if dim_scores[d] == 100.0 and any(r["failed"] > 0 for r in RESULTS if r["dimension"] == d):
        dim_scores[d] = 99.9
overall_exact = float(np.mean(list(dim_exact.values())))
overall = round(overall_exact, 1)
mean_rule_kpi = round(
    float(np.mean([r["kpi_unrounded"] for r in RESULTS if r["kpi_unrounded"] is not None])), 1
)
counts = {
    s: sum(1 for r in RESULTS if r["status"] == s) for s in ("PASS", "WARN", "FAIL", "NOT CHECKED")
}

# ---------------------------------------------------------------- record level: tickets with no problem
# Per-ticket rules are the rules with a pass mask on tickets. Tickets a rule does not check count as passing.
# Left out of the "no problem" count: IN-03 (old codes fail by design), TI-02 (open is not an error), UN-03 (a signal).
RMAP = {r["id"]: r for r in RESULTS}
PT = {rid: m.reindex(T.index, fill_value=True).astype(bool) for rid, m in TICKET_MASKS.items()}
LEFT_OUT = {"IN-03", "TI-02", "UN-03"}


def all_pass(ids):
    """True for the tickets that pass every rule in ids."""
    ok = pd.Series(True, index=T.index)
    for rid in ids:
        ok &= PT[rid]
    return ok


def share(ok):
    """How many tickets are True, out of how many, and the percentage."""
    return {"tickets": int(ok.sum()), "of": int(len(ok)), "pct": round(float(100.0 * ok.mean()), 1)}


clean_ids = [rid for rid in PT if rid not in LEFT_OUT]
clean_ok = all_pass(clean_ids)
co_missing = [rid for rid in PT if rid.startswith("CO-") and rid != "CO-08"]
va_ids = [rid for rid in PT if rid.startswith("VA-")]
record_level = {
    "per_ticket_rules": sorted(PT),
    "left_out_of_no_problem_count": sorted(LEFT_OUT),
    "tickets_with_no_problem": share(clean_ok),
    "tickets_with_no_problem_rules_at_99_or_95_only": share(
        all_pass([rid for rid in clean_ids if RMAP[rid]["threshold_pct"] >= 95])
    ),
    "tickets_with_an_empty_field": share(~all_pass(co_missing)),
    "tickets_with_an_empty_field_or_the_placeholder": share(~all_pass(co_missing + ["CO-08"])),
    "tickets_failing_a_validity_rule": share(~all_pass(va_ids)),
    "tickets_failing_a_validity_rule_without_va05": share(
        ~all_pass([v for v in va_ids if v != "VA-05"])
    ),
    "tickets_with_a_problem_failing_co08": int((~clean_ok & ~PT["CO-08"]).sum()),
    "tickets_with_a_problem_failing_cs04": int((~clean_ok & ~PT["CS-04"]).sum()),
    "tickets_with_a_problem_failing_only_co08_or_cs04": int(
        (~clean_ok & all_pass([r for r in clean_ids if r not in ("CO-08", "CS-04")])).sum()
    ),
    "per_dimension_tickets_passing_all_its_per_ticket_rules": {
        d: share(all_pass([rid for rid in PT if RMAP[rid]["dimension"] == d]))
        for d in DIMENSIONS
        if any(RMAP[rid]["dimension"] == d for rid in PT)
    },
}

# ---------------------------------------------------------------- columns of the main file that no rule checks
RULE_COLS = {
    "Call Number",
    "Date/time of creation",
    "Completion Date",
    "Closure Date",
    "Category",
    "Subcategory",
    "Closure Code",
    "Status",
    "Call Type",
    "Suppliers.SupplierID",
    "Operator Group",
    "Site (Caller)",
} | set(AC_FIELDS)
not_in_rules = [c for c in data_cols if c not in RULE_COLS]
prog_by_status = T.groupby("status")["Progress"].nunique(dropna=False)
status_by_prog = T.groupby(T["Progress"].astype(str))["status"].nunique()
prog_str = T["Progress"].astype(str)
usual_prog = prog_str.groupby(T["status"]).transform(lambda s: s.value_counts().index[0])
lead_s = (T["completed"] - T["created"]).dt.total_seconds()
both = lead_s.notna() & T["Actual duration"].notna()
other_columns = {
    "main_file_columns": len(data_cols),
    "columns_in_no_rule": not_in_rules,
    "progress_follows_from_status_on_all_tickets": bool((prog_by_status == 1).all()),
    "status_values": int(len(prog_by_status)),
    "statuses_with_more_than_one_progress_value": int((prog_by_status > 1).sum()),
    "tickets_progress_not_the_usual_for_status": int((prog_str != usual_prog).sum()),
    "progress_empty": int(T["Progress"].isna().sum()),
    "progress_values_that_cover_more_than_one_status": int((status_by_prog > 1).sum()),
    "completed_flag_true": int(T["Completed"].astype(bool).sum()),
    "completed_flag_equals_completed_status": int(
        (T["Completed"].astype(bool) == T["is_completed"]).sum()
    ),
    "closed_flag_true": int(T["Closed"].astype(bool).sum()),
    "closed_flag_equals_closure_date_filled": int(
        (T["Closed"].astype(bool) == T["Closure Date"].notna()).sum()
    ),
    "closure_date_filled_afgemeld": int(
        (T["Closure Date"].notna() & (T["status"] == "Afgemeld")).sum()
    ),
    "tickets_afgemeld": int((T["status"] == "Afgemeld").sum()),
    "closure_date_filled_gereed_gemeld": int(
        (T["Closure Date"].notna() & (T["status"] == "Gereed gemeld")).sum()
    ),
    "tickets_gereed_gemeld": int((T["status"] == "Gereed gemeld").sum()),
    "on_hold_duration_zero": int(
        (pd.to_numeric(T["'On Hold' duration"], errors="coerce") == 0).sum()
    ),
    "adjusted_equals_actual_duration": int((T["Adjusted duration"] == T["Actual duration"]).sum()),
    "correlation_actual_duration_with_lead_time": round(
        float(np.corrcoef(T.loc[both, "Actual duration"].astype(float), lead_s[both])[0, 1]), 3
    ),
}

months = pd.period_range("2025-01", "2026-09", freq="M")
trend_rows = []
co_ids = [r["id"] for r in RESULTS if r["dimension"] == "Completeness" and r["id"] in TICKET_MASKS]
for mth in months:
    row = {"month": str(mth), "tickets": int((T["month"] == mth).sum())}
    for rid in TREND_RULES:
        msk = TICKET_MASKS[rid]
        mm = T.loc[msk.index, "month"] == mth
        row[rid] = round(100.0 * msk[mm].mean(), 1) if mm.sum() else None
        row["n_" + rid] = int(mm.sum())
    tm = T["month"] == mth
    row["no_problem_pct"] = round(100.0 * clean_ok[tm].mean(), 1) if tm.sum() else None
    vals = []
    for rid in co_ids:
        msk = TICKET_MASKS[rid]
        mm = T.loc[msk.index, "month"] == mth
        if mm.sum():
            vals.append(100.0 * msk[mm].mean())
    row["completeness_score"] = round(float(np.mean(vals)), 1) if vals else None
    trend_rows.append(row)

notes = [
    "Thresholds are our proposal, to agree with CEVA: 99 for keys, joins and masking, 95 for fields and checks the helper "
    "proposes or depends on (CO-08, CS-04 and TI-01 included), 90 for the rest. "
    "Status: PASS if KPI >= threshold, WARN if within 5 points below, else FAIL (KPI rounded to 1 decimal; a rule with "
    "any failed record shows at most 99.9).",
    "Dimension score = mean of the unrounded KPIs of its rules; overall score = mean of the unrounded dimension scores "
    "(each dimension weighs the same). Both are rounded only for display, and a dimension with any failed record "
    "shows at most 99.9.",
    "Record level: a ticket has no problem when it passes every per-ticket rule except IN-03 (old codes fail by design), "
    "TI-02 (open is not an error) and UN-03 (a signal). A ticket that a rule does not check counts as passing that rule.",
    "Delivery history: 28 Sep 2026 first ticket export (CSV, no text, no supplier IDs); 2 Oct ticket xlsx with supplier IDs "
    "(no Site); 3 Oct Request and Action text; 5 Oct ticket xlsx with Site (Caller) back (main file). The same text file came "
    "in two encodings; only the UTF-8 copy is in the shared folder, so the Windows-1252 copy is not re-checked here.",
    "Unique tickets = main file after drop_duplicates() on all columns; every per-ticket rule counts unique tickets.",
    "The export date used for range and timeliness checks is the delivery date of the main file (5 Oct 2026). The ticket "
    "data itself stops earlier (see TI-01 measures), so the extract was made before delivery.",
    "CO-08 and CS-03: the placeholder supplier is the single most frequent Supplier ID (above 5 percent of filled tickets). "
    "CS-03 leaves it out; the count with it is in the measures.",
    "Site (Caller) is the caller's office, not the warehouse site; Operator Group is the warehouse site.",
    "VA-02 splits by Completion Date (open tickets count as current), following the switch to the 34 codes on 4 Feb 2025. "
    "IN-03 checks all codes against the current reference only, so old numbered codes fail there by design.",
    "VA-05 and VA-06 count shapes only: a 13-digit number may also be another kind of reference; masked addresses "
    "(token_999 at the masking domain) are not counted as raw emails. Titles (Brief Description) are not anonymised and are not checked here.",
    "CS-05 is left out of the monthly trends because it passed on every ticket of the 5 Oct file. CS-05 compares the request log header (minute precision) with the creation time floored to the minute, tolerance 1 minute.",
    "UN-03 is a signal, not proof: two different tickets can carry the same form text (for example one per product).",
    "AC-01 uses CEVA's one-day sample (110 tickets) as a small source of truth. Status, Completion Date and Closure Date can "
    "change after the sample was taken (the sample was taken before final closure; see the AC-01 measures), so they are "
    "reported in the measures but left out of the KPI. The sample's Supplier "
    "column holds a masked name, not an ID, so it is not compared.",
    "AC-02 covers only tickets where the bol form states the stream (Owner, Seller ID or Leverancier line), read with "
    "ceva_helper.core.pipeline (stream_from_form).",
    "RE-02 uses calendar days from the first to the last creation day; holidays show up as low outliers. The measures "
    "mark Dutch public holidays (New Year, Easter Monday, King's Day, Liberation Day in lustrum years, Ascension Day, "
    "Whit Monday, Christmas and Boxing Day); the rule itself does not skip them yet.",
    "TI-01 uses a 30-day window before delivery; the window length is our choice.",
    "Not checked: Target date validity (it can be after the export), the 1041 s handling-time metric (no column holds it), "
    "the re-measuring log and VW dimension sheets of the sample, the guideline documents. Columns of the main file "
    "that no rule checks are listed in summary.other_columns, with simple counts.",
    "Exception lists with Call Numbers are written only to 'CEVA shared data/12 Data quality checks' (local, git-ignored). "
    "This JSON holds counts and value shapes only.",
]

summary = {
    "run_date": dt.date.today().isoformat(),
    "files_checked": [a["file"] for a in avail],
    "records_per_file": {a["file"]: a["rows"] for a in avail},
    "delivery_date_main_file": EXPORT_DATE.strftime("%Y-%m-%d"),
    "newest_ticket_created": newest.strftime("%Y-%m-%d"),
    "unique_tickets_main_file": int(len(T)),
    "rules": len(RESULTS),
    "overall_quality_score": overall,
    "overall_quality_score_unrounded": round(overall_exact, 3),
    "dimension_scores": dim_scores,
    "dimension_scores_unrounded": {d: round(v, 3) for d, v in dim_exact.items()},
    "mean_of_all_rule_kpis": mean_rule_kpi,
    "status_counts": counts,
    "record_level": record_level,
    "other_columns": other_columns,
}
result = {
    "summary": summary,
    "rules": RESULTS,
    "trends": {
        "rules": TREND_RULES,
        "completeness_score": "mean monthly KPI of the per-ticket completeness rules",
        "no_problem_pct": "share of tickets created that month that pass every per-ticket rule "
        "(IN-03, TI-02 and UN-03 left out)",
        "n_<rule>": "records the rule checked that month",
        "months": trend_rows,
    },
    "notes": notes,
}

# ======================================================================== history: one row per delivery
HIST = OUT / "dq_history.csv"
hist_row = {
    "run_date": summary["run_date"],
    "delivery_date": summary["delivery_date_main_file"],
    "tickets_file": FN["tickets_main"],
    "newest_ticket_created": summary["newest_ticket_created"],
    "overall_quality_score": overall,
    "no_problem_pct": record_level["tickets_with_no_problem"]["pct"],
}
hist_row.update({r["id"]: r["kpi_pct"] for r in RESULTS})
hist = []
if HIST.exists():
    with HIST.open(encoding="utf-8", newline="") as fh:
        hist = list(csv.DictReader(fh))
# a re-run on the same delivery replaces its row; a new delivery adds a row
hist = [
    h
    for h in hist
    if not (
        h.get("delivery_date") == hist_row["delivery_date"]
        and h.get("tickets_file") == hist_row["tickets_file"]
    )
]
prev = sorted(
    [h for h in hist if h.get("delivery_date", "") < hist_row["delivery_date"]],
    key=lambda h: h["delivery_date"],
)
comparison = None
if prev:
    last = prev[-1]
    flagged = []
    for r in RESULTS:
        old = last.get(r["id"])
        old = float(old) if old not in (None, "") else None
        below = (
            r["threshold_pct"] >= 95
            and r["kpi_pct"] is not None
            and r["kpi_pct"] < r["threshold_pct"]
        )
        drop = old is not None and r["kpi_pct"] is not None and old - r["kpi_pct"] > 1
        if below or drop:
            flagged.append(
                {
                    "id": r["id"],
                    "kpi_now": r["kpi_pct"],
                    "kpi_before": old,
                    "threshold": r["threshold_pct"],
                    "below_threshold": below,
                    "dropped_more_than_1": drop,
                }
            )
    comparison = {"previous_delivery": last["delivery_date"], "flagged_rules": flagged}
result["comparison_with_previous_delivery"] = comparison
hist.append({k: str(v) for k, v in hist_row.items()})
fields = list(hist_row.keys())
for h in hist:
    for k in h:
        if k not in fields:
            fields.append(k)
with HIST.open("w", encoding="utf-8", newline="") as fh:
    w = csv.DictWriter(fh, fieldnames=fields)
    w.writeheader()
    for h in sorted(hist, key=lambda h: h.get("delivery_date", "")):
        w.writerow(h)

# ======================================================================== write exceptions (local only)
for old in EXC_DIR.glob("exceptions_*.csv"):
    old.unlink()
n_exc_files = 0
for r in RESULTS:
    if r["status"] in ("WARN", "FAIL") and r["id"] in EXC:
        EXC[r["id"]].to_csv(
            EXC_DIR / f"exceptions_{r['id']}.csv", index=False, encoding="utf-8-sig"
        )
        n_exc_files += 1

# ======================================================================== privacy scan of the JSON
json_text = json.dumps(
    result,
    indent=2,
    ensure_ascii=True,
    default=lambda o: o.item() if hasattr(o, "item") else str(o),
)
SCAN = {
    "ITEM token": r"ITEM\d",
    "Call Number": r"\b[A-Z]\d{4} \d{4}\b",
    "13-digit number": r"(?<!\d)\d{13}(?!\d)",
    "person token": r"(PERSON|OPERATOR|NAME)_\d",
    "email": r"[A-Za-z0-9_.\-]+@[A-Za-z0-9\-]+\.",
    "long digit run (id-like)": r"(?<![\d.])\d{6,}(?![\d.])",
    "supplier id": r"\b\d{3,}-[rR]\b",
    "case token": r"\[CASE:",
    "non-ascii": r"[^\x00-\x7f]",
}


def _real(match):
    """Shapes use 9 for every digit, so a match made only of 9s (and letters a) is a shape, not a value."""
    m = match if isinstance(match, str) else match[0]
    digits = re.sub(r"\D", "", m)
    return not digits or set(digits) != {"9"}


def _strings(o):
    """All strings in the result (keys and values). Numbers are counts, so only text can leak a value."""
    if isinstance(o, dict):
        for kk, vv in o.items():
            yield str(kk)
            yield from _strings(vv)
    elif isinstance(o, (list, tuple)):
        for vv in o:
            yield from _strings(vv)
    elif isinstance(o, str):
        yield o


scan_text = "\n".join(_strings(json.loads(json_text)))
hits = {"non-ascii in file": len(re.findall(r"[^\x00-\x7f]", json_text))}
for k, p in SCAN.items():
    found = [mm.group(0) for mm in re.finditer(p, scan_text)]
    hits[k] = (
        sum(1 for f in found if _real(f))
        if k in ("Call Number", "13-digit number", "long digit run (id-like)", "supplier id")
        else len(found)
    )
if any(hits.values()):
    print("PRIVACY SCAN FAILED, counts per pattern:", hits)
    for k, p in SCAN.items():
        for mm in re.finditer(p, scan_text):
            if k in (
                "Call Number",
                "13-digit number",
                "long digit run (id-like)",
                "supplier id",
            ) and not _real(mm.group(0)):
                continue
            print(f"  {k}: match length {len(mm.group(0))}, shape {shape(mm.group(0), 16)}")
    sys.exit(1)
(OUT / "dq_results.json").write_text(json_text, encoding="utf-8")

# ======================================================================== charts
NAVY, RED, GREY, GREEN, AMBER = "#0A1A44", "#C70F2D", "#8A94A6", "#2E7D5B", "#B7791F"
INK, INK2, GRID = "#1B1F2A", "#5B6475", "#E3E6EC"
STATUS_COL = {"PASS": GREEN, "WARN": AMBER, "FAIL": RED}
avail_fonts = {f.name for f in font_manager.fontManager.ttflist}
plt.rcParams.update(
    {
        "font.family": "Segoe UI" if "Segoe UI" in avail_fonts else "DejaVu Sans",
        "font.size": 10,
        "axes.edgecolor": GRID,
        "axes.labelcolor": INK2,
        "axes.titlecolor": INK,
        "xtick.color": INK2,
        "ytick.color": INK2,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "figure.facecolor": "white",
        "axes.facecolor": "white",
        "savefig.facecolor": "white",
    }
)


def style_ax(ax, grid_axis="x"):
    """Give a chart the report style (light grid, no tick marks)."""
    ax.grid(axis=grid_axis, color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    ax.spines["left"].set_color(GRID)
    ax.spines["bottom"].set_color(GRID)
    ax.tick_params(length=0)


# 1) KPI by dimension
fig, ax = plt.subplots(figsize=(9, 5.2))
names = [d for d in DIMENSIONS if d in dim_scores][::-1]
vals = [dim_scores[d] for d in names]
nrules = {d: sum(1 for r in RESULTS if r["dimension"] == d) for d in names}
cols = [NAVY if v >= 95 else RED for v in vals]
nfail = {d: sum(1 for r in RESULTS if r["dimension"] == d and r["status"] == "FAIL") for d in names}
XMIN = 80
ax.barh(
    [f"{d} ({nrules[d]} rules{', ' + str(nfail[d]) + ' FAIL' if nfail[d] else ''})" for d in names],
    [v - XMIN for v in vals],
    left=XMIN,
    color=cols,
    height=0.6,
)
for i, v in enumerate(vals):
    ax.text(v + 0.2, i, f"{v:.1f}", va="center", color=INK, fontsize=10)
ax.axvline(95, color=GREY, linestyle="--", linewidth=1.2)
ax.text(95.15, -0.62, "reference line 95 (not a pass mark)", color=INK2, fontsize=9, va="center")
ax.set_xlim(XMIN, 102)
ax.set_xticks(range(XMIN, 101, 5))
ax.set_xlabel("Dimension score (mean KPI of its rules); axis starts at 80")
style_ax(ax)
fig.suptitle(
    f"Data quality by dimension - total score {overall:.1f}",
    x=0.02,
    ha="left",
    fontsize=13,
    fontweight="bold",
    color=INK,
)
ax.set_title(
    "CEVA ticket export, text and reference files. Red = below the reference line. A dimension above it can still hold a FAIL rule.",
    loc="left",
    fontsize=9,
    color=INK2,
)
fig.tight_layout()
fig.savefig(CHARTS / "kpi_by_dimension.png", dpi=200)
plt.close(fig)

# 2) completeness by column
co = sorted([r for r in RESULTS if r["dimension"] == "Completeness"], key=lambda r: r["kpi_pct"])
fig, ax = plt.subplots(figsize=(9, 6))
labels = [r["short_name"].replace(" filled", "") + f"  [{r['id']}]" for r in co]
vals = [r["kpi_pct"] for r in co]
cols = [NAVY if r["status"] == "PASS" else RED for r in co]
ax.barh(labels, vals, color=cols, height=0.62)
for i, r in enumerate(co):
    ax.plot([r["threshold_pct"]] * 2, [i - 0.38, i + 0.38], color=INK, linewidth=1.4)
    ax.text(101.5, i, f"{r['kpi_pct']:.1f}%", va="center", color=INK, fontsize=9.5)
ax.set_xlim(0, 110)
ax.set_xticks(range(0, 101, 20))
ax.set_xlabel("% of records filled")
style_ax(ax)
from matplotlib.lines import Line2D  # noqa: E402
from matplotlib.patches import Patch  # noqa: E402

ax.legend(
    handles=[
        Patch(color=NAVY, label="meets threshold"),
        Patch(color=RED, label="below threshold"),
        Line2D([0], [0], color=INK, linewidth=1.4, label="threshold (proposal)"),
    ],
    loc="upper center",
    bbox_to_anchor=(0.45, -0.1),
    ncol=3,
    frameon=False,
    fontsize=9,
)
fig.suptitle(
    "Completeness per key field", x=0.02, ha="left", fontsize=13, fontweight="bold", color=INK
)
ax.set_title(
    f"Unique tickets in the main file (n = {len(T):,}); closure fields on completed tickets only; text fields from the text file.",
    loc="left",
    fontsize=9,
    color=INK2,
)
fig.tight_layout()
fig.savefig(CHARTS / "completeness_by_column.png", dpi=200)
plt.close(fig)

# 3) trends (small multiples)
tr = pd.DataFrame(trend_rows)
x = np.arange(len(tr))
panels = TREND_RULES + ["completeness_score"]
rmap = {r["id"]: r for r in RESULTS}
ncol = 2
nrow = math.ceil(len(panels) / ncol)
fig, axes = plt.subplots(nrow, ncol, figsize=(12, 2.6 * nrow), sharex=True)
for ax, pid in zip(axes.flat, panels, strict=False):
    y = tr[pid].astype(float)
    if pid == "completeness_score":
        title, thr = "Completeness score (mean of completeness rules)", 95
    else:
        title, thr = f"{pid}  {rmap[pid]['short_name']}", rmap[pid]["threshold_pct"]
    n = tr["n_" + pid] if pid != "completeness_score" else tr["tickets"]
    ax2 = ax.twinx()  # light bars: records checked per month (the denominator)
    ax2.bar(x, n, color="#EEF0F4", width=0.7, zorder=0)
    ax2.set_ylim(0, float(n.max()) * 4.5 if n.max() else 1)
    ax2.set_yticks([])
    for s in ax2.spines.values():
        s.set_visible(False)
    title += f"   (n = {int(n.iloc[0]):,} in {tr['month'].iloc[0]}, {int(n.iloc[-1]):,} in {tr['month'].iloc[-1]})"
    ax.set_zorder(ax2.get_zorder() + 1)
    ax.patch.set_visible(False)
    ax.plot(x, y, color=NAVY, linewidth=2, marker="o", markersize=3.5)
    ax.axhline(thr, color=GREY, linestyle="--", linewidth=1)
    lo = float(np.nanmin(y.values)) if y.notna().any() else 90
    ax.set_ylim(max(0, min(lo, thr) - 3), 100.8)
    ax.set_title(title, loc="left", fontsize=9, color=INK)
    ax.set_ylabel("% pass")
    style_ax(ax, "y")
for ax in axes.flat[len(panels) :]:
    ax.axis("off")
ticks = [i for i, mth in enumerate(tr["month"]) if mth.endswith(("-01", "-04", "-07", "-10"))]
for ax in axes[-1]:
    ax.set_xticks(ticks)
    ax.set_xticklabels([tr["month"][i] for i in ticks])
    ax.set_xlabel("Creation month")
fig.suptitle(
    "Data quality KPIs per creation month (Jan 2025 to Sep 2026)",
    x=0.02,
    y=0.995,
    ha="left",
    fontsize=13,
    fontweight="bold",
    color=INK,
)
fig.text(
    0.02,
    0.958,
    "Each panel has its own y-range. Dashed line = threshold (proposal to agree with CEVA). "
    "Grey bars = records the rule checked that month (n in the title for the first and last month).",
    fontsize=9,
    color=INK2,
)
fig.tight_layout(rect=(0, 0, 1, 0.945))
fig.savefig(CHARTS / "trends.png", dpi=200)
plt.close(fig)

# 4) dashboard
fig = plt.figure(figsize=(14, 8))
gs = fig.add_gridspec(2, 4, height_ratios=[1, 2.1], hspace=0.35, wspace=0.25)


def tile(ax, big, label, color):
    """Draw one dashboard tile: a big number with a label under it."""
    ax.set_xticks([])
    ax.set_yticks([])
    for s in ax.spines.values():
        s.set_visible(True)
        s.set_color(GRID)
    ax.add_patch(
        plt.Rectangle((0, 0), 0.025, 1, transform=ax.transAxes, color=color, clip_on=False)
    )
    ax.text(
        0.08,
        0.6,
        big,
        transform=ax.transAxes,
        fontsize=30,
        fontweight="bold",
        color=INK,
        va="center",
    )
    ax.text(
        0.08,
        0.2,
        label,
        transform=ax.transAxes,
        fontsize=9.5,
        color=INK2,
        va="center",
        linespacing=1.3,
    )


nop = record_level["tickets_with_no_problem"]
tile(
    fig.add_subplot(gs[0, 0]),
    f"{nop['pct']:.1f}%",
    f"tickets with no problem\n({nop['tickets']:,} of {nop['of']:,}; total score {overall:.1f})",
    NAVY,
)
tile(fig.add_subplot(gs[0, 1]), str(counts["PASS"]), f"rules PASS (of {len(RESULTS)})", GREEN)
tile(fig.add_subplot(gs[0, 2]), str(counts["WARN"]), "rules WARN (within 5 points)", AMBER)
tile(fig.add_subplot(gs[0, 3]), str(counts["FAIL"]), "rules FAIL", RED)

ax = fig.add_subplot(gs[1, :2])
y = tr["no_problem_pct"].astype(float)
y8 = tr["CO-08"].astype(float)
ax.plot(x, y, color=NAVY, linewidth=2, marker="o", markersize=4, label="tickets with no problem")
ax.plot(x, y8, color=RED, linewidth=1.6, marker="o", markersize=3, label="CO-08 supplier ID real")
ax.set_ylim(max(0, min(float(np.nanmin(y)), float(np.nanmin(y8))) - 3), 100.5)
ax.set_xticks(ticks)
ax.set_xticklabels([tr["month"][i] for i in ticks])
ax.set_xlabel("Creation month")
ax.set_ylabel("% of tickets")
ax.legend(loc="lower left", frameon=False, fontsize=9)
ax.set_title(
    "Tickets with no problem, and the supplier rule, per month",
    loc="left",
    fontsize=11,
    color=INK,
    fontweight="bold",
)
style_ax(ax, "y")

ax = fig.add_subplot(gs[1, 2:])
ax.axis("off")
worst = sorted(
    [r for r in RESULTS if r["kpi_pct"] is not None],
    key=lambda r: r["kpi_pct"] - r["threshold_pct"],
)[:5]
ax.set_title(
    "Five rules with the smallest margin to their threshold",
    loc="left",
    fontsize=11,
    color=INK,
    fontweight="bold",
)
hdrs = ["Rule", "Name", "KPI", "Target", "Status"]
xs = [0.0, 0.13, 0.70, 0.81, 0.92]
yy = 0.92
for xx, h in zip(xs, hdrs, strict=False):
    ax.text(xx, yy, h, fontsize=9.5, color=INK2, fontweight="bold", transform=ax.transAxes)
ax.plot([0, 1], [yy - 0.04, yy - 0.04], color=GRID, transform=ax.transAxes, linewidth=1)
for i, r in enumerate(worst):
    yy = 0.78 - i * 0.15
    name = r["short_name"] if len(r["short_name"]) <= 38 else r["short_name"][:36] + ".."
    ax.text(xs[0], yy, r["id"], fontsize=10, color=INK, transform=ax.transAxes)
    ax.text(xs[1], yy, name, fontsize=10, color=INK, transform=ax.transAxes)
    ax.text(xs[2], yy, f"{r['kpi_pct']:.1f}%", fontsize=10, color=INK, transform=ax.transAxes)
    ax.text(xs[3], yy, f"{r['threshold_pct']}%", fontsize=10, color=INK2, transform=ax.transAxes)
    ax.text(
        xs[4],
        yy,
        r["status"],
        fontsize=10,
        color=STATUS_COL.get(r["status"], INK),
        fontweight="bold",
        transform=ax.transAxes,
    )
    ax.plot([0, 1], [yy - 0.05, yy - 0.05], color=GRID, transform=ax.transAxes, linewidth=0.6)

fig.suptitle(
    "CEVA SSA data quality dashboard", x=0.02, ha="left", fontsize=15, fontweight="bold", color=INK
)
fig.text(
    0.02,
    0.925,
    f"{len(RESULTS)} rules over 9 dimensions on {len(avail)} files; {len(T):,} unique tickets. "
    f"Run {summary['run_date']}. Thresholds are a proposal to agree with CEVA.",
    fontsize=9.5,
    color=INK2,
)
fig.savefig(CHARTS / "dashboard.png", dpi=200, bbox_inches="tight")
plt.close(fig)

# ======================================================================== console output (counts only)
print(
    f"\nOverall quality score: {overall} (unrounded {overall_exact:.3f}); mean of all rule KPIs {mean_rule_kpi}"
)
print("Dimension scores:", dim_scores)
print("Status counts:", counts)
print("Tickets with no problem:", record_level["tickets_with_no_problem"])
if comparison:
    print(
        f"Compared with delivery {comparison['previous_delivery']}: {len(comparison['flagged_rules'])} rule(s) flagged"
    )
    for f_ in comparison["flagged_rules"]:
        print("  ", f_)
else:
    print("No earlier delivery in dq_history.csv, so nothing to compare yet.")
print(f"{'id':6} {'kpi':>6} {'thr':>4} {'status':6} {'records':>8} {'failed':>7}  name")
for r in RESULTS:
    print(
        f"{r['id']:6} {r['kpi_pct']!s:>6} {r['threshold_pct']:>4} {r['status']:6} {r['records_checked']:>8} "
        f"{r['failed']:>7}  {r['short_name']}"
    )
print(f"\nPrivacy scan of JSON: all {len(SCAN)} patterns 0 hits")
print(f"Exception files written: {n_exc_files}; charts: 4; done in {time.time() - T0:.0f} s")

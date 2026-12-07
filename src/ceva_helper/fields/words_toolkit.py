"""The words toolkit in ONE file (CEVA Logistics ticket stream).

The helper uses only the training and prediction functions of this file (through fields/ensemble.py
and fields/field_model.py). The commands below are our own analysis tools and are not needed to run
the helper: they expect a data file that is not in this package and write files with ticket text into
the folder they are run from. 'labels' lists tickets where the model and the saved label differ; it is
a hint for a review, not a verdict on anyone's work.

Commands (default data file: data_mail.parquet); not part of this handover, do not run them:
    check                    leak check: real EANs / emails in ticket text, item-ID consistency
    train                    extract fields, train calibrated models, pick thresholds on
                             validation, report on the test slice
    train --groups           same, with confusable subcategory pairs as ONE suggestion
    audit [--groups]         per-subcategory table (run after train)
    labels                   tickets where the model and the saved label differ -> label_review.csv
    apply                    apply the domain lead's decisions -> data_mail_fixed.parquet
    all                      check + train + audit + train --groups + audit --groups + labels
    options: --data <file>   --review <csv for apply>

Writes: prefill_models[_grouped].joblib, prefill_predictions[_grouped].pkl, label_review.csv,
        label_crosstab.csv, data_mail_fixed.parquet.
ANONYMISE label_review.csv before sharing it: it contains ticket text.
"""

import argparse
import re
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.calibration import CalibratedClassifierCV
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression, SGDClassifier
from sklearn.model_selection import StratifiedKFold, cross_val_predict
from sklearn.pipeline import make_pipeline

# ======================= inlined: text cleaning =======================
GREETING = re.compile(r"^\s*(hi|hey|hallo|beste|dag|goedemorgen|goedemiddag)\b[^\n]*\n", re.I)
CLOSING = re.compile(
    r"(met vriendelijke groet|vriendelijke groet|groet(en)?|mvg|bedankt|alvast bedankt|"
    r"thanks|kind regards|best regards)[\s\S]*$",
    re.I,
)
EMAIL = re.compile(r"\S+@\S+")
LONG_NUM = re.compile(r"\b\d{6,}\b")  # EANs, order numbers
ANY_NUM = re.compile(r"\d+")


def clean_text(t: str) -> str:
    """Clean an email text: drop greeting, closing, emails and numbers, then lower-case it."""
    if not isinstance(t, str):
        return ""
    t = t.replace("\r", "")
    t = GREETING.sub("", t, count=1)
    t = CLOSING.sub("", t)
    t = EMAIL.sub(" ", t)
    t = LONG_NUM.sub(" ", t)
    t = ANY_NUM.sub(" ", t)
    return re.sub(r"\s+", " ", t).strip().lower()


# ================= inlined: rule-based field extraction ================


# ---------------------------------------------------------------- schema
@dataclass
class TicketFields:
    """Fields that the rules read from one ticket email."""

    template: str = "free_text"  # dc_partnervraag | internal_form | free_text
    language: str | None = None  # nl | en
    case_id: str | None = None  # from subject: [CASE:...]
    location: str | None = None  # normalised: BFC1, BFC2, BFCXL1, VW, IDK, PW, BRC ...
    seller_id: str | None = None
    request_type: str | None = None  # normalised, see REQUEST_TYPES
    request_type_raw: str | None = None
    logpad: str | None = None  # the partner-side category path
    eans: list = field(default_factory=list)
    shipment_ids: list = field(default_factory=list)
    packlist_ids: list = field(default_factory=list)
    count_triples: list = field(default_factory=list)  # (announced, received, sellable)
    problem_text: str | None = None


# --------------------------------------------------------------- patterns
RE_EAN = re.compile(r"\b(ITEM\d{6,}|\d{13})\b")
RE_CASE = re.compile(r"\[CASE:([^\]]+)\]", re.I)
RE_SELLER = re.compile(r"seller\s*id\s*[:\-]?\s*\*?\s*(\d{4,9})", re.I)
LOC_CODES = r"(BFC\s?-?\s?XL\s?\d?|BFC\s?-?\s?\d|BFC|VEERWEG|VW|IDK|PAKKETWEG|PW|BRC)"
RE_LOC = re.compile(
    r"(?:locatie|location|warehouse)\s*[:\-]?\s*\*?\s*\(?\s*" + LOC_CODES + r"\b", re.I
)
RE_TYPE = re.compile(r"type(?:\s+verzoek)?\s*\*?\s*[:\-]\s*\*?\s*([^\n\*]{3,40})", re.I)
RE_LOGPAD = re.compile(r"logpad\s*:\s*([^\n]{3,120})", re.I)
RE_SHIP = re.compile(
    r"(?:shipment\s*id|shipment|zending(?:sreferentie)?)\s*[:#\-]?\s*\[?\s*([A-Z0-9]{5,15})\]?",
    re.I,
)
RE_PACK = re.compile(
    r"(?:packlist|paklijst|pakbon)\s*(?:\+\s*delivery\s*date)?\s*[:#\-]?\s*\(?\[?\s*([A-Z0-9]{5,20})",
    re.I,
)
# EAN followed by exactly three numbers: "[57] - [75] - [75]", "24-13-13", "36, 36, 36"
RE_TRIPLE_BRACKET = re.compile(
    r"(?:ITEM\d{6,}|\b\d{13}\b)[^\w\n]{0,4}(\d+|\u2013)[^\w\n]{1,6}(\d+|\u2013)[^\w\n]{1,6}(\d+|\u2013)(?!\d)"
)
RE_TRIPLE_WORDS = re.compile(
    r"voorgemeld\s*[:=]?\s*(\d+|\u2013|-)[,;\s]+ontvangen\s*[:=]?\s*(\d+|\u2013|-)[,;\s]+verkoopbaar\s*[:=]?\s*(\d+|\u2013|-)",
    re.I,
)
RE_PROBLEM = re.compile(
    r"(?:probleembeschrijving(?:/\s*te onderzoeken)?|vraag/\s*beschrijving|extra informatie|"
    r"question/other info)\s*\*?\s*[:\-]\s*\*?\s*(.+?)(?:\n\s*\n|\*\s*(?:locatie|seller|ean|type)|$)",
    re.I | re.S,
)

REQUEST_TYPES = {
    "voorraadcontrole": "stock_check",
    "voorraadcheck": "stock_check",
    "voorraad incorrect": "stock_check",
    "surplus": "surplus",
    "missende items": "missing_items",
    "missende items/zending": "missing_items",
    "hermeting": "remeasure",
    "verpakkingsafmetingen": "remeasure",
    "afmetingen": "remeasure",
    "retouren": "returns",
    "retour": "returns",
    "ander": "other",
    "overig": "other",
}


def _num(x):
    return None if x in ("\u2013", "-") else int(x)


def _norm_loc(raw: str) -> str | None:
    if not raw:
        return None
    s = re.sub(r"[\s\-]+", "", raw).upper()
    if s.startswith("VEERWEG") or s == "VW":
        return "VW"
    if s.startswith("PW") or s.startswith("PAKKETWEG"):
        return "PW"
    return s


def _norm_type(raw: str) -> str | None:
    if not raw:
        return None
    r = raw.strip().lower().rstrip(" .*")
    for k, v in REQUEST_TYPES.items():
        if r.startswith(k):
            return v
    return None


def detect_language(text: str) -> str:
    """Guess the language of a text ("nl" or "en") by counting common words."""
    low = text.lower()
    nl = sum(w in low for w in (" het ", " de ", " een ", "collega", "alvast", "graag", " niet "))
    en = sum(w in low for w in (" the ", " please ", " could you", "thank", " we ", " is "))
    return "nl" if nl >= en else "en"


# -------------------------------------------------------------- extractor
def extract(body: str, subject: str = "") -> TicketFields:
    """Read the rule-based fields from one email body and its subject."""
    body = body if isinstance(body, str) else ""
    subject = subject if isinstance(subject, str) else ""
    f = TicketFields()

    if "partnervraag waarbij" in body:
        f.template = "dc_partnervraag"
    elif re.search(r"EAN\(s\) and quantity|Question/other info", body):
        f.template = "internal_form"

    f.language = detect_language(" " + body[:1500] + " ")

    m = RE_CASE.search(subject)
    f.case_id = m.group(1) if m else None

    m = RE_SELLER.search(body)
    f.seller_id = m.group(1) if m else None

    m = RE_LOC.search(body)
    f.location = _norm_loc(m.group(1)) if m else None

    m = RE_TYPE.search(body)
    if m:
        f.request_type_raw = m.group(1).strip()
        f.request_type = _norm_type(f.request_type_raw)

    m = RE_LOGPAD.search(body)
    f.logpad = m.group(1).strip() if m else None

    f.eans = list(dict.fromkeys(RE_EAN.findall(body)))
    f.shipment_ids = list(dict.fromkeys(RE_SHIP.findall(body)))[:5]
    f.packlist_ids = list(dict.fromkeys(RE_PACK.findall(body)))[:5]

    triples = [tuple(_num(x) for x in t) for t in RE_TRIPLE_BRACKET.findall(body)]
    triples += [tuple(_num(x) for x in t) for t in RE_TRIPLE_WORDS.findall(body)]
    f.count_triples = triples

    m = RE_PROBLEM.search(body)
    if m:
        f.problem_text = re.sub(r"\s+", " ", m.group(1)).strip()[:600]
    return f


def extract_df(df: pd.DataFrame, body_col="email_body", subj_col="email_subject") -> pd.DataFrame:
    """Run extract() on every row and add the fields as x_ columns."""
    rows = [
        asdict(extract(b, s if subj_col in df.columns else ""))
        for b, s in zip(df[body_col], df.get(subj_col, [""] * len(df)), strict=False)
    ]
    out = pd.DataFrame(rows, index=df.index)
    return pd.concat([df, out.add_prefix("x_")], axis=1)


def coverage_report(res: pd.DataFrame):
    """Print how often each extracted field was found."""
    cols = [c for c in res.columns if c.startswith("x_")]
    print("\n=== Field coverage (share of tickets where the field was found) ===")
    for c in cols:
        s = res[c]
        filled = s.map(
            lambda v: (
                v not in (None, [], "", "free_text") and not (isinstance(v, float) and pd.isna(v))
            )
        )
        print(f"{c:<22} {filled.mean():6.1%}")
    print("\nTemplate mix:\n", res["x_template"].value_counts(normalize=True).round(3).to_string())
    print(
        "\nRequest type (normalised):\n",
        res["x_request_type"].value_counts(dropna=False).to_string(),
    )
    print("\nLocation:\n", res["x_location"].value_counts(dropna=False).head(12).to_string())


# ============================ pipeline ================================

# ----------------------------------------------------------------- config
DATE_COL = "Date/time of creation"
TEXT_COL = "email_body"
SUBJ_COL = "email_subject"
CAT, SUB = "Category", "Subcategory"
TARGET_PRECISION = 0.97
MIN_SUPPORT = 50  # min tickets above a threshold before trusting its precision
SUB_CLASS_MIN_PRECISION = 0.95  # per-subcategory floor, measured on VALIDATION (not test)
SUB_CLASS_MIN_SUPPORT = 20  # fewer validation fills than this = cannot be verified -> manual
MIN_SUB_TRAIN = 30  # subcategories with fewer training tickets are dropped
# Optional hand-picked never-fill subcategories (lower-case), e.g. if the client says a label is
# unreliable. EMPTY BY DEFAULT: the per-subcategory check on the validation slice decides.
NOISY_SUBS = set()
# --groups: treat confusable subcategory pairs (found by label_audit.py) as ONE suggestion, so the agent
# picks between two instead of 20+. OFF by default; confirm with the domain lead that the pairs really
# are interchangeable before using it for anything but "what if" numbers.
USE_GROUPS = False  # set by the command line (--groups)
SUFFIX = ""
DATA_FILE = None  # set by the command line (--data)
_G1 = "Correctie verzoek / Informatievoorziening"
_G2 = "Missende items / Surplus"
PROPOSED_GROUPS = {
    ("1. Voorraadcheck", "Correctie verzoek"): _G1,
    ("1. Voorraadcheck", "Informatievoorziening"): _G1,
    ("2. Receiving", "Missende items"): _G2,
    ("2. Receiving", "Surplus"): _G2,
}
SPLIT = (0.70, 0.15, 0.15)  # fit / validation (thresholds) / test (report), by time


DEFAULT_DATA_FILE = "data_mail.parquet"  # used when no file is given on the command line


def load_data(path: str = None) -> pd.DataFrame:
    """Load the ticket data: command-line argument if given, else DEFAULT_DATA_FILE."""
    path = path or DATA_FILE or DEFAULT_DATA_FILE
    if not Path(path).exists():
        sys.exit(f"File not found: {path}  (run `ls` to see the files in this folder)")
    ext = Path(path).suffix.lower()
    if ext in (".pkl", ".pickle"):
        # The data file is our own local export, so loading the pickle is safe.
        return pd.read_pickle(path)  # noqa: S301
    if ext == ".csv":
        return pd.read_csv(path, parse_dates=[DATE_COL])
    if ext == ".parquet":
        return pd.read_parquet(path)
    if ext in (".xlsx", ".xls"):
        return pd.read_excel(path)
    sys.exit(f"Unsupported file type: {ext}")


# --------------------------------------------------------------- features
def build_text(df: pd.DataFrame) -> pd.Series:
    """Cleaned text + tokens from the rule-based extraction (request type, location, template)."""
    ex = extract_df(df, TEXT_COL, SUBJ_COL)
    clean = df[TEXT_COL].map(clean_text)
    tokens = (
        "req_"
        + ex["x_request_type"].fillna("none").astype(str)
        + " loc_"
        + ex["x_location"].fillna("none").astype(str)
        + " tpl_"
        + ex["x_template"].astype(str)
    )
    return (clean + " " + tokens.str.lower()).rename("feat")


def make_model(n_min_class: int):
    """Build a TF-IDF plus calibrated logistic regression pipeline."""
    cv = int(min(3, max(2, n_min_class)))
    base = LogisticRegression(max_iter=1000, class_weight="balanced")
    return make_pipeline(
        TfidfVectorizer(ngram_range=(1, 2), min_df=3, sublinear_tf=True),
        CalibratedClassifierCV(base, method="sigmoid", cv=cv),
    )


def fit_models(train: pd.DataFrame):
    """Train the category model and one subcategory model per category."""
    cat_model = make_model(train[CAT].value_counts().min())
    cat_model.fit(train["feat"], train[CAT])

    sub_models = {}
    for cat, g in train.groupby(CAT):
        counts = g[SUB].value_counts()
        keep = counts[counts >= MIN_SUB_TRAIN].index
        g = g[g[SUB].isin(keep)]
        if g[SUB].nunique() == 0:
            continue
        if g[SUB].nunique() == 1:
            sub_models[cat] = ("const", g[SUB].iloc[0])  # only one subcategory: nothing to decide
            continue
        m = make_model(g[SUB].value_counts().min())
        m.fit(g["feat"], g[SUB])
        sub_models[cat] = m
    return cat_model, sub_models


# -------------------------------------------------------------- prediction
def predict(df: pd.DataFrame, cat_model, sub_models) -> pd.DataFrame:
    """Predict category and subcategory, each with a confidence, for every ticket."""
    out = pd.DataFrame(index=df.index)
    proba = cat_model.predict_proba(df["feat"])
    out["pred_category"] = cat_model.classes_[proba.argmax(1)]
    out["conf_category"] = proba.max(1)

    out["pred_subcategory"] = None
    out["conf_subcategory"] = 0.0
    for cat, m in sub_models.items():
        idx = out.index[out["pred_category"] == cat]
        if len(idx) == 0:
            continue
        if isinstance(m, tuple):  # constant subcategory
            out.loc[idx, "pred_subcategory"] = m[1]
            out.loc[idx, "conf_subcategory"] = out.loc[idx, "conf_category"].values
            continue
        p = m.predict_proba(df.loc[idx, "feat"])
        out.loc[idx, "pred_subcategory"] = m.classes_[p.argmax(1)]
        # end-to-end confidence: the subcategory is only as good as the category beneath it
        out.loc[idx, "conf_subcategory"] = p.max(1) * out.loc[idx, "conf_category"].values
    return out


# -------------------------------------------------------------- thresholds
def pick_threshold(
    conf: np.ndarray, correct: np.ndarray, target=TARGET_PRECISION, min_n=MIN_SUPPORT
):
    """Lowest threshold whose filled set reaches the target precision (with enough support)."""
    order = np.argsort(-conf)
    c, ok = conf[order], correct[order]
    prec = np.cumsum(ok) / np.arange(1, len(ok) + 1)
    valid = np.where((prec >= target) & (np.arange(1, len(ok) + 1) >= min_n))[0]
    if len(valid) == 0:
        return None
    return float(c[valid.max()])  # most coverage that still meets the target


def sweep(conf, correct, name):
    """Print coverage and precision at a few fixed thresholds."""
    print(f"\n--- {name}: precision vs coverage ---")
    print(f"{'threshold':>9} {'coverage':>9} {'precision':>10}")
    for t in (0.5, 0.6, 0.7, 0.8, 0.9, 0.95):
        m = conf >= t
        if m.sum() == 0:
            print(f"{t:>9.2f} {0:>9.1%} {'-':>10}")
        else:
            print(f"{t:>9.2f} {m.mean():>9.1%} {correct[m].mean():>10.1%}")


def derive_manual_subs(pv: pd.DataFrame, y_true: pd.Series, t_sub):
    """Return the (category, subcategory) pairs that stay manual, plus the per-pair table.

    (category, subcategory) pairs that fail a per-class check on the VALIDATION slice stay manual.
    Keyed by BOTH names: the same subcategory name (e.g. 'Diverse vragen bol.') can behave very
    differently under different categories. Chosen on validation so the test slice stays honest.
    """
    d = pv.copy()
    d["true"] = y_true.values
    d = d[
        d["pred_subcategory"].notna()
        & (d["conf_subcategory"] >= (t_sub if t_sub is not None else 2.0))
    ]
    d = d[~d["pred_subcategory"].str.lower().isin(NOISY_SUBS)]
    d["ok"] = d["pred_subcategory"] == d["true"]
    g = d.groupby(["pred_category", "pred_subcategory"])["ok"].agg(n="size", prec="mean")
    manual = set(g.index[(g["n"] < SUB_CLASS_MIN_SUPPORT) | (g["prec"] < SUB_CLASS_MIN_PRECISION)])
    return manual, g


def is_manual(pred: pd.DataFrame, manual_subs) -> pd.Series:
    """True where the predicted (category, subcategory) is on the kept-manual list.

    Also accepts plain names (older saved models) and matches them in any category.
    """
    pairs = {m for m in manual_subs if isinstance(m, tuple)}
    names = {m.lower() for m in manual_subs if isinstance(m, str)}
    return pd.Series(
        [
            ((c, sub) in pairs) or (str(sub).lower() in names)
            for c, sub in zip(pred["pred_category"], pred["pred_subcategory"], strict=False)
        ],
        index=pred.index,
    )


def apply_fill_flags(pred: pd.DataFrame, t_cat, t_sub, manual_subs=frozenset()) -> pd.DataFrame:
    """Mark which predicted fields are sure enough to pre-fill."""
    pred = pred.copy()
    pred["fill_category"] = pred["conf_category"] >= (t_cat if t_cat is not None else 2.0)
    noisy = pred["pred_subcategory"].fillna("").str.lower().isin(NOISY_SUBS)
    manual = is_manual(pred, manual_subs)
    pred["fill_subcategory"] = (
        (pred["conf_subcategory"] >= (t_sub if t_sub is not None else 2.0))
        & ~noisy
        & ~manual
        & pred["fill_category"]
    )
    return pred


# ------------------------------------------------------------- single ticket
def prefill_ticket(body: str, subject: str, models: dict) -> dict:
    """What the agent sees in TOPdesk: values to confirm, empty where the system is unsure."""
    row = pd.DataFrame({TEXT_COL: [body], SUBJ_COL: [subject]})
    row["feat"] = build_text(row)
    p = predict(row, models["cat"], models["sub"])
    p = apply_fill_flags(
        p, models["t_cat"], models["t_sub"], models.get("manual_subs", set())
    ).iloc[0]
    f = extract(body, subject)
    return {
        "site": f.location,
        "seller_id": f.seller_id,
        "eans": f.eans,
        "shipment_ids": f.shipment_ids,
        "packlist_ids": f.packlist_ids,
        "request_type": f.request_type,
        "case_id": f.case_id,
        "category": p["pred_category"] if p["fill_category"] else None,
        "category_confidence": round(float(p["conf_category"]), 3),
        "subcategory": p["pred_subcategory"] if p["fill_subcategory"] else None,
        "subcategory_confidence": round(float(p["conf_subcategory"]), 3),
        "needs_human": not (p["fill_category"] and p["fill_subcategory"]),
    }


# ------------------------------------------------------------------- main
def run_pipeline():
    """Train the models, pick thresholds on validation and report on the test slice."""
    print("Loading data...", flush=True)
    df = load_data().dropna(subset=[TEXT_COL, CAT, SUB]).copy()
    df = df.sort_values(DATE_COL).reset_index(drop=True)
    if USE_GROUPS:
        df[SUB + "_orig"] = df[SUB]
        df[SUB] = [
            PROPOSED_GROUPS.get((c, sub), sub) for c, sub in zip(df[CAT], df[SUB], strict=False)
        ]
        print("GROUPED subcategories ON:", sorted(set(PROPOSED_GROUPS.values())), flush=True)
    print(
        f"Loaded {len(df)} tickets. Extracting fields and building features "
        "(about a minute on 38k tickets)...",
        flush=True,
    )
    df["feat"] = build_text(df)
    df = df[df["feat"].str.len() > 0]

    n = len(df)
    i1, i2 = int(n * SPLIT[0]), int(n * (SPLIT[0] + SPLIT[1]))
    fit, val, test = df.iloc[:i1], df.iloc[i1:i2], df.iloc[i2:]
    print(f"fit {len(fit)} | val {len(val)} | test {len(test)}  (split by time, oldest -> newest)")

    print("Training calibrated models (a few minutes)...", flush=True)
    cat_model, sub_models = fit_models(fit)
    print(f"subcategory models trained for: {sorted(sub_models)}")

    # thresholds from validation
    pv = predict(val, cat_model, sub_models)
    t_cat = pick_threshold(pv["conf_category"].values, (pv["pred_category"] == val[CAT]).values)
    sub_ok = (pv["pred_subcategory"] == val[SUB]).values
    sub_mask = pv["pred_subcategory"].notna().values
    t_sub = pick_threshold(pv["conf_subcategory"].values[sub_mask], sub_ok[sub_mask])
    print(
        f"\nthresholds for {TARGET_PRECISION:.0%} precision on validation: "
        f"category={t_cat}, subcategory={t_sub}"
    )
    if t_cat is None or t_sub is None:
        print(
            "  (None = target precision not reachable with enough support: that field should stay manual)"
        )

    manual_subs, g_val = derive_manual_subs(pv, val[SUB], t_sub)
    print(
        f"\nPer-subcategory check on VALIDATION (filled at threshold; manual if n<{SUB_CLASS_MIN_SUPPORT} "
        f"or precision<{SUB_CLASS_MIN_PRECISION:.0%}):"
    )
    print(g_val.assign(prec=g_val["prec"].round(3)).sort_values("n", ascending=False).to_string())
    print("Kept manual (not auto-filled):", sorted(manual_subs) or "none")

    # honest report on the later test slice
    pt = predict(test, cat_model, sub_models)
    cat_ok = (pt["pred_category"] == test[CAT]).values
    sweep(pt["conf_category"].values, cat_ok, "Category")
    sub_ok_t = (pt["pred_subcategory"] == test[SUB]).values
    sweep(pt["conf_subcategory"].values, sub_ok_t, "Subcategory (end-to-end)")

    pt = apply_fill_flags(pt, t_cat, t_sub, manual_subs)
    print("\n=== TEST, at the chosen thresholds ===")
    for field_, ok in (("category", cat_ok), ("subcategory", sub_ok_t)):
        m = pt[f"fill_{field_}"].values
        prec = ok[m].mean() if m.any() else float("nan")
        print(f"{field_:<12} filled {m.mean():6.1%} of tickets | precision when filled {prec:6.1%}")
    both = pt["fill_category"] & pt["fill_subcategory"]
    print(f"fully pre-filled (category + subcategory): {both.mean():.1%} of tickets")

    # where does the system abstain? (useful for the BRD and the domain lead)
    print("\nAbstain rate by true category:")
    print((~pt["fill_subcategory"]).groupby(test[CAT]).mean().round(3).to_string())

    joblib.dump(
        {
            "cat": cat_model,
            "sub": sub_models,
            "t_cat": t_cat,
            "t_sub": t_sub,
            "manual_subs": manual_subs,
        },
        f"prefill_models{SUFFIX}.joblib",
    )
    out = (
        pd.concat([test[["Call Number", CAT, SUB]], pt], axis=1)
        if "Call Number" in test
        else pd.concat([test[[CAT, SUB]], pt], axis=1)
    )
    out.to_pickle(f"prefill_predictions{SUFFIX}.pkl")
    print(f"\nSaved prefill_models{SUFFIX}.joblib and prefill_predictions{SUFFIX}.pkl")


# ============================================================== subcategory audit
def run_audit():
    """Per-subcategory audit of the saved predictions (run after train)."""
    _m = joblib.load(f"prefill_models{SUFFIX}.joblib")
    # subcategories the pipeline kept manual, chosen on the VALIDATION slice (plus any hand-picked ones)
    manual = _m.get("manual_subs", set())
    print("Kept manual by the validation check (category | subcategory):")
    for m in sorted(manual, key=str):
        print("  ", " | ".join(m) if isinstance(m, tuple) else m)
    if not manual:
        print("   none")

    # The predictions file was written by run_pipeline() on this computer, so it is safe to load.
    p = pd.read_pickle(f"prefill_predictions{SUFFIX}.pkl")  # noqa: S301
    p["correct"] = p["pred_subcategory"] == p["Subcategory"]

    def _is_manual(c, s):
        return ((c, s) in manual) or (
            str(s).lower() in {m.lower() for m in manual if isinstance(m, str)}
        )

    p["pred_is_manual"] = [
        _is_manual(c, s) for c, s in zip(p["pred_category"], p["pred_subcategory"], strict=False)
    ]
    p["abstain_manual"] = ~p["fill_subcategory"] & p["pred_is_manual"]
    p["abstain_lowconf"] = ~p["fill_subcategory"] & ~p["pred_is_manual"]

    g = p.groupby(["Category", "Subcategory"])
    t = pd.DataFrame(
        {
            "n": g.size(),
            "filled": g["fill_subcategory"].mean(),
            "prec_when_filled": g.apply(
                lambda d: (
                    d.loc[d["fill_subcategory"], "correct"].mean()
                    if d["fill_subcategory"].any()
                    else float("nan")
                )
            ),
            "acc_if_always_filled": g["correct"].mean(),
            "abstain_manual": g["abstain_manual"].mean(),
            "abstain_lowconf": g["abstain_lowconf"].mean(),
            "median_conf": g["conf_subcategory"].median(),
        }
    )
    pd.set_option("display.width", 200)
    pd.set_option("display.max_rows", 60)
    print("\n=== Per subcategory (test slice), sorted by size ===")
    print(t.sort_values("n", ascending=False).head(30).round(2).to_string())

    # Coverage left on the table: abstained tickets where the prediction was actually right
    lost = p[~p["fill_subcategory"] & p["correct"]]
    print(
        f"\nAbstained but prediction was correct: {len(lost)} tickets "
        f"({len(lost) / len(p):.1%} of test). Of these, kept manual by the validation check: {lost['abstain_manual'].mean():.0%}"
    )

    # Which predicted subcategories are never filled?
    never = p.groupby("pred_subcategory")["fill_subcategory"].mean()
    print("\nPredicted subcategories filled less than 10% of the time:")
    print(never[never < 0.10].round(2).to_string())

    # Top confusions between subcategories inside the same category
    wrong = p[~p["correct"] & p["pred_subcategory"].notna()]
    print("\nTop subcategory confusions (true -> predicted):")
    print(
        wrong.groupby(["Category", "Subcategory", "pred_subcategory"])
        .size()
        .sort_values(ascending=False)
        .head(12)
        .to_string()
    )


# =============================================================== label audit
MIN_CLASS = 10  # combined labels with fewer tickets are skipped (cannot cross-validate)
SUSPECT_CONF = 0.80  # model must be at least this sure of a different label to flag a ticket
SNIPPET = 300


def run_label_audit():
    """List tickets where the model and the saved label differ; save the two review files."""
    df = load_data().dropna(subset=[TEXT_COL, CAT, SUB]).copy()
    df = df.reset_index(drop=True)
    print(f"Loaded {len(df)} tickets. Extracting fields...", flush=True)
    ex = extract_df(df, TEXT_COL, SUBJ_COL)
    df["feat"] = build_text(df).values
    df["x_request_type"] = ex["x_request_type"].values
    df["x_request_type_raw"] = ex["x_request_type_raw"].values
    df["label"] = df[CAT].astype(str) + " | " + df[SUB].astype(str)

    # --- 1. what the form says vs what was filed (direct evidence on label consistency)
    known = df[df["x_request_type"].notna()]
    ct = pd.crosstab(known["x_request_type"], known[CAT], margins=True)
    print(
        f"\n=== Request type in the text vs filed Category ({len(known)} tickets with a 'Type verzoek') ==="
    )
    print(ct.to_string())
    ct.to_csv("label_crosstab.csv")

    # --- 2. out-of-fold predictions on category | subcategory
    vc = df["label"].value_counts()
    ok = df["label"].isin(vc[vc >= MIN_CLASS].index)
    d = df[ok].reset_index(drop=True)
    print(
        f"\nCross-validating on {len(d)} tickets in {d['label'].nunique()} category|subcategory classes "
        "(5 folds, takes a few minutes)...",
        flush=True,
    )
    model = make_pipeline(
        TfidfVectorizer(ngram_range=(1, 2), min_df=3, sublinear_tf=True, max_features=60000),
        SGDClassifier(loss="log_loss", alpha=2e-5, max_iter=30, tol=None, random_state=0),
    )
    skf = StratifiedKFold(n_splits=5, shuffle=True, random_state=0)
    proba = cross_val_predict(
        model, d["feat"], d["label"], cv=skf, method="predict_proba", n_jobs=-1
    )
    classes = np.array(sorted(d["label"].unique()))
    idx = {c: i for i, c in enumerate(classes)}
    d["p_label"] = proba[np.arange(len(d)), d["label"].map(idx).values]
    d["suggested"] = classes[proba.argmax(1)]
    d["p_suggested"] = proba.max(1)

    sus = d[(d["suggested"] != d["label"]) & (d["p_suggested"] >= SUSPECT_CONF)].copy()
    print(
        f"\nTickets where the model and the saved label differ: {len(sus)} of {len(d)} tickets ({len(sus) / len(d):.1%}). "
        f"(model >= {SUSPECT_CONF:.0%} sure of a different label; a lower-bound hint of confident disagreements, not a verdict)"
    )

    # --- 3. confusable pairs and merge candidates
    pairs = sus.groupby(["label", "suggested"]).size().sort_values(ascending=False)
    print("\nMost common differences (saved label -> model's label):")
    print(pairs.head(15).to_string())
    both = {}
    for (a, b), n in pairs.items():
        key = tuple(sorted((a, b)))
        both.setdefault(key, [0, 0])[0 if a < b else 1] += n
    cand = [(k, v[0] + v[1]) for k, v in both.items() if v[0] >= 5 and v[1] >= 5]
    print("\nMerge candidates (confused in BOTH directions, 5+ tickets each way):")
    for (a, b), n in sorted(cand, key=lambda x: -x[1])[:10]:
        print(f"  {n:>4}  {a}   <->   {b}")
    if not cand:
        print("  none")

    # --- 4. review file for the domain lead
    out = sus.sort_values("p_suggested", ascending=False)
    cols = ["Call Number"] if "Call Number" in out.columns else []
    out = out.assign(
        snippet=out[TEXT_COL].astype(str).str.replace(r"\s+", " ", regex=True).str[:SNIPPET]
    )
    keep = cols + [CAT, SUB, "suggested", "p_suggested", "p_label", "x_request_type_raw", "snippet"]
    out = out[keep].round({"p_suggested": 3, "p_label": 3})
    out["reviewer_decision"] = ""  # keep / change / unsure
    out["correct_label"] = ""  # fill "Category | Subcategory" when changing
    out.to_csv("label_review.csv", index=False)
    print(f"\nSaved label_review.csv ({len(out)} rows) and label_crosstab.csv")
    print(
        "Next: domain lead fills reviewer_decision / correct_label, then run: python -m ceva_helper.fields.words_toolkit apply"
    )


# =========================================================== apply label fixes
def run_apply_fixes(review_path="label_review.csv"):
    """Apply label corrections confirmed by the domain lead (reviewer_decision == change)."""
    if not Path(review_path).exists():
        sys.exit(
            f"{review_path} not found. Run `python -m ceva_helper.fields.words_toolkit labels` first to create it, "
            "then have the domain lead fill in reviewer_decision / correct_label."
        )
    df = load_data()
    rv = pd.read_csv(review_path, dtype=str).fillna("")
    if not (rv["reviewer_decision"].str.strip() != "").any():
        sys.exit("No reviewer_decision filled in yet. Nothing to apply.")
    rv = rv[
        (rv["reviewer_decision"].str.lower().str.strip() == "change")
        & rv["correct_label"].str.contains(r"\|")
    ]
    if "Call Number" not in rv.columns or "Call Number" not in df.columns:
        sys.exit("Need a 'Call Number' column in both files to match tickets.")
    split = rv["correct_label"].str.split(r"\s*\|\s*", n=1, expand=True)
    fix = pd.DataFrame(
        {
            "Call Number": rv["Call Number"],
            "new_cat": split[0].str.strip(),
            "new_sub": split[1].str.strip(),
        }
    )
    fix = fix.drop_duplicates("Call Number", keep="last")
    df["Category_orig"] = df[CAT]
    df["Subcategory_orig"] = df[SUB]
    m = df.merge(fix, on="Call Number", how="left")
    changed = m["new_cat"].notna()
    m.loc[changed, CAT] = m.loc[changed, "new_cat"]
    m.loc[changed, SUB] = m.loc[changed, "new_sub"]
    m = m.drop(columns=["new_cat", "new_sub"])
    m["label_fixed"] = changed
    m.to_parquet("data_mail_fixed.parquet")
    print(
        f"Applied {int(changed.sum())} corrections out of {len(fix)} approved rows "
        f"({len(m)} tickets total). Saved data_mail_fixed.parquet"
    )
    print(
        m.loc[changed]
        .groupby(["Category_orig", CAT])
        .size()
        .sort_values(ascending=False)
        .head(10)
        .to_string()
    )
    print(
        "Next: python -m ceva_helper.fields.words_toolkit train --data data_mail_fixed.parquet   "
        "(report original-label AND corrected-label results separately)"
    )


# ================================================================= leak check
def run_check():
    """Did real identifiers slip into the ticket text? Are item IDs consistent?"""
    df = load_data()
    t = df[TEXT_COL].fillna("")
    print(f"Tickets: {len(df)}")
    print(
        "tickets with 13-digit numbers (possible real EANs):",
        int(t.str.contains(r"\b\d{13}\b").sum()),
    )
    print("tickets with email addresses:", int(t.str.contains(r"[\w.]+@[\w.]+\.\w+").sum()))
    ids = t.str.findall(r"ITEM\d{6,}").map(set).explode().dropna()
    vc = ids.value_counts()
    print("distinct item IDs:", ids.nunique(), "| IDs seen in 2+ tickets:", int((vc > 1).sum()))
    print(
        "If the first two counts are above zero, report it to the client with the anonymisation question."
    )


# ========================================================================= CLI
def set_mode(groups=False):
    """Switch grouped subcategories on or off and set the output file suffix."""
    global USE_GROUPS, SUFFIX
    USE_GROUPS = groups
    SUFFIX = "_grouped" if groups else ""


def banner(text):
    """Print a section title between two lines."""
    print("\n" + "=" * 78 + f"\n  {text}\n" + "=" * 78, flush=True)


def main():
    """Read the command line and run the chosen command."""
    global DATA_FILE
    ap = argparse.ArgumentParser(description="SSA pre-fill toolkit")
    ap.add_argument(
        "command",
        nargs="?",
        default="all",
        choices=["check", "train", "audit", "labels", "apply", "all"],
    )
    ap.add_argument(
        "--data", default=DEFAULT_DATA_FILE, help="ticket data (.parquet .csv .pkl .xlsx)"
    )
    ap.add_argument(
        "--groups", action="store_true", help="grouped subcategory suggestions (train/audit)"
    )
    ap.add_argument(
        "--review", default="label_review.csv", help="reviewed csv for the apply command"
    )
    a = ap.parse_args()
    DATA_FILE = a.data
    set_mode(a.groups)

    if a.command == "check":
        run_check()
    elif a.command == "train":
        run_pipeline()
    elif a.command == "audit":
        run_audit()
    elif a.command == "labels":
        run_label_audit()
    elif a.command == "apply":
        run_apply_fixes(a.review)
    else:  # all
        banner("1/6  Leak check")
        run_check()
        banner("2/6  Train (normal subcategories)")
        set_mode(False)
        run_pipeline()
        banner("3/6  Audit (normal)")
        run_audit()
        banner("4/6  Train (grouped subcategories, what-if)")
        set_mode(True)
        run_pipeline()
        banner("5/6  Audit (grouped)")
        run_audit()
        banner("6/6  Label audit")
        set_mode(False)
        run_label_audit()
        banner("Done. Manual steps left")
        print(
            "1. Anonymise label_review.csv and send it to the domain lead.\n"
            "2. After they fill reviewer_decision / correct_label:  python -m ceva_helper.fields.words_toolkit apply\n"
            "3. Then:  python -m ceva_helper.fields.words_toolkit train --data data_mail_fixed.parquet"
        )


if __name__ == "__main__":
    main()

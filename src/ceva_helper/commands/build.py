"""Build a simulated TOPdesk database from CEVA's exports, plus the helper's own store.

Run once (and again after every new export), in the code folder (the one with pyproject.toml):
    uv run ceva-build

It reads the two export files named in settings.py (CEVA_TICKETS_FILE and CEVA_TEXT_FILE) and
learns from the tickets created before CEVA_TEST_START (default 2026-07-01).

It makes two SQLite files in  <CEVA_DATA_DIR>/10 Simulated TOPdesk (Plan B)/ :
  simulated_topdesk.sqlite  = the "source system": one row per ticket, like TOPdesk (fields + first email + conversation)
  helper_store.sqlite       = what the helper learns and keeps: lookup rules, product lines (history), test results
"""

import argparse
import json
import re
import sqlite3
import sys
import time

import pandas as pd

from ceva_helper.core.pipeline import (
    ITEM,
    clean_email,
    norm_location,
    product_codes,
    read_form,
    require_export_mode,
    run,
)
from ceva_helper.core.settings import DATA_DIR, TEST_START, TEXT_FILE, TICKETS_FILE

DATA = DATA_DIR  # CEVA's files and our data folders; set with CEVA_DATA_DIR (see settings.py)
OUT = DATA / "10 Simulated TOPdesk (Plan B)"


def learn(df, key, target, min_share=0.6, min_count=5):
    """Learn key -> most common target, kept only when it is clear (share) and common (count)."""
    g = df.dropna(subset=[key, target]).groupby(key)[target]
    stats = pd.DataFrame(
        {
            "value": g.agg(lambda s: s.value_counts().index[0]),
            "share": g.agg(lambda s: s.value_counts(normalize=True).iloc[0]),
            "count": g.size(),
        }
    ).reset_index()
    return stats[(stats["share"] >= min_share) & (stats["count"] >= min_count)]


def main(argv=None):
    """Build the two SQLite files and print the scores (ceva-build). Returns the exit code."""
    argparse.ArgumentParser(
        prog="ceva-build",
        description=(
            "Build the simulated TOPdesk and the helper store in <CEVA_DATA_DIR>/10 Simulated "
            "TOPdesk (Plan B), from the two export files (CEVA_TICKETS_FILE, CEVA_TEXT_FILE). "
            "It learns from the tickets before CEVA_TEST_START and tests on the ones from it."
        ),
    ).parse_args(argv)
    # The build learns from the export text, so it refuses to start in live text mode.
    require_export_mode("ceva-build")

    out = OUT
    for path in (TICKETS_FILE, TEXT_FILE):
        if not path.exists():
            raise SystemExit(
                f"Export file not found: {path}. Check CEVA_DATA_DIR, or set CEVA_TICKETS_FILE / CEVA_TEXT_FILE."
            )
    # only year-month-day: pandas would read 01-07-2026 as 7 January without an error
    test_start = TEST_START
    try:
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", test_start.strip()):
            raise ValueError(test_start)
        test_start = str(pd.Timestamp(test_start.strip()).date())
    except ValueError:
        raise SystemExit(
            f"CEVA_TEST_START is not a date: {test_start!r}. Use the form 2026-07-01."
        ) from None
    train_end = test_start  # rules learn from tickets created before this date
    # the replay and the scores use tickets created from test_start (never seen when learning)
    out.mkdir(exist_ok=True)
    t0 = time.time()

    # ---------------------------------------------------------------- 1. the simulated TOPdesk (source system)
    tickets = pd.read_excel(
        TICKETS_FILE,
        sheet_name="first line call",
    ).drop_duplicates()
    tickets["Call Number"] = tickets["Call Number"].astype(str).str.strip()
    text = pd.read_csv(
        TEXT_FILE,
        dtype=str,
        keep_default_na=False,
        encoding="utf-8-sig",
    )
    text = text.rename(columns={"naam": "Call Number", "verzoek": "request", "actie": "action"})
    text["Call Number"] = text["Call Number"].str.strip()
    incidents = tickets.merge(text, on="Call Number", how="inner", validate="one_to_one")

    with sqlite3.connect(out / "simulated_topdesk.sqlite") as db:
        incidents.to_sql("incidents", db, if_exists="replace", index=False)
        db.execute('CREATE INDEX IF NOT EXISTS ix_call ON incidents("Call Number")')
    print(f"simulated TOPdesk: {len(incidents)} tickets  ({time.time() - t0:.0f} s)")

    # ---------------------------------------------------------------- 2. read every first email once
    incidents["created"] = pd.to_datetime(incidents["Date/time of creation"])
    incidents["completed"] = pd.to_datetime(incidents["Completion Date"])
    parts = incidents["request"].map(clean_email)
    bodies = parts.map(lambda p: p["body"])
    forms = bodies.map(read_form)
    incidents["e_type"] = forms.map(
        lambda f: f.get("type", {}).get("value", "").lower().strip() or None
    )
    incidents["e_location"] = forms.map(
        lambda f: norm_location(f.get("location", {}).get("value", "")) or None
    )

    all_codes = bodies.str.findall(ITEM).explode().dropna()
    # the zero code: in the anonymised export the number 0 is one ITEM token
    zero_code = all_codes.value_counts().index[0]
    print(f"emails read  ({time.time() - t0:.0f} s)")

    # ---------------------------------------------------------------- 3. learn the lookup rules (training tickets only)
    # current label lists only
    train = incidents[(incidents["created"] >= "2025-02-04") & (incidents["created"] < train_end)]
    lookups = {
        "category": learn(train, "e_type", "Category"),
        "subcategory": learn(train, "e_type", "Subcategory"),
        "site": learn(train, "e_location", "Operator Group"),
    }

    # ---------------------------------------------------------------- 4. product lines (the history table)
    lines = (
        pd.DataFrame(
            {
                "Call Number": incidents["Call Number"],
                "code": bodies.map(lambda b: product_codes(b, zero_code)),
                "created": incidents["created"],
                "completed": incidents["completed"],
                "Closure Code": incidents["Closure Code"],
            }
        )
        .explode("code")
        .dropna(subset=["code"])
    )
    print(f"lookups and {len(lines)} product lines  ({time.time() - t0:.0f} s)")

    # ---------------------------------------------------------------- 5. score the engine on tickets it never saw
    test = incidents[incidents["created"] >= test_start].copy()
    if test.empty:
        # the scores and the replay need tickets the rules never saw
        raise SystemExit(
            f"No ticket was created on or after CEVA_TEST_START ({test_start}), so there is nothing to "
            "test on. Choose an earlier day: the build always keeps the tickets from that day as test tickets."
        )
    lk = {k: dict(zip(v.iloc[:, 0], v["value"], strict=False)) for k, v in lookups.items()}
    # list() first: dict() on a GroupBy object fails, because GroupBy has a .keys attribute
    by_code = dict(list(lines.groupby("code")))
    results = [run(row, lk, by_code, zero_code) for _, row in test.iterrows()]

    scores = {}
    for field, truth in [
        ("Category", "Category"),
        ("Subcategory", "Subcategory"),
        ("Call Type", "Call Type"),
        ("Operator Group", "Operator Group"),
        ("Supplier", "Suppliers.SupplierID"),
    ]:
        proposed = [r["proposals"].get(field, (None,))[0] for r in results]
        actual = test[truth].astype(str).str.lower().str.strip().tolist()
        has = [p is not None for p in proposed]
        right = [
            p is not None and str(p).lower().strip() == a
            for p, a in zip(proposed, actual, strict=False)
        ]
        scores[field] = {
            "proposed_for": round(100 * sum(has) / len(has), 1),
            "right_when_proposed": round(100 * sum(right) / max(sum(has), 1), 1),
            "right_of_all": round(100 * sum(right) / len(has), 1),
        }
    kinds = pd.Series([r["kind"]["kind"] for r in results]).value_counts().to_dict()
    checked = [r["check"]["complete"] for r in results if r["check"]["complete"] is not None]
    with_codes = [r for r in results if r["codes"]]
    hist_hit = sum(any(h["answered"] > 0 for h in r["history"]) for r in with_codes)
    open_hit = sum(any(h["open_calls"] for h in r["history"]) for r in with_codes)
    summary = {
        "test_tickets": len(test),
        "test_from": test_start,
        "test_to": str(test["created"].max().date()),
        "train_tickets": len(train),
        "fields": scores,
        "kinds": kinds,
        "template_checked": len(checked),
        "template_complete": sum(checked),
        "tickets_with_products": len(with_codes),
        "history_answered_60d": hist_hit,
        "history_open": open_hit,
    }

    # per replay email: how many EAN codes, and how many days ago the longest-ago EAN check was (within the 60-day window)
    replay_index = pd.DataFrame(
        [
            {
                "Call Number": row["Call Number"],
                "n_ean": len(r["codes"]),
                "max_gap_days": max(
                    [(row["created"] - h["last_date"]).days for h in r["history"] if h["answered"]],
                    default=None,
                ),
            }
            for (_, row), r in zip(test.iterrows(), results, strict=False)
        ]
    )

    with sqlite3.connect(out / "helper_store.sqlite") as db:
        replay_index.to_sql("replay_index", db, if_exists="replace", index=False)
        for name, df in lookups.items():
            df.to_sql(f"lookup_{name}", db, if_exists="replace", index=False)
        lines.to_sql("product_lines", db, if_exists="replace", index=False)
        pd.DataFrame(
            {"zero_code": [zero_code], "train_end": [train_end], "test_start": [test_start]}
        ).to_sql("settings", db, if_exists="replace", index=False)
        pd.DataFrame({"summary": [json.dumps(summary, default=str)]}).to_sql(
            "test_results", db, if_exists="replace", index=False
        )

    print(f"done in {time.time() - t0:.0f} s")
    print(json.dumps(summary, indent=2, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())

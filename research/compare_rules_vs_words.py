"""Fair test: our rules (ceva_helper.core.pipeline) against Marin's model (ceva_helper.fields.words_toolkit).

THE SAME EXAM FOR BOTH
  test   = tickets created on or after 1 Jul 2026 that have the agent's Category and Subcategory (the answer key)
  learn  = tickets created from 4 Feb 2025 (the current label list) to 30 Jun 2026
           our rules learn their lookup tables from all of them;
           Marin's model trains on the oldest 70/85 and picks its threshold on the newest 15/85 (his own method)

FOUR NUMBERS PER METHOD (on Category, Subcategory, and the pair Category + Subcategory)
  proposed             share of test tickets where the method fills in a value
  right when proposed  of those, the share that equals what the agent chose
  right of all         share of ALL test tickets that got a right value: the work saved
  wrong of all         share of ALL test tickets that got a wrong value: the risk the agent has to catch

EXTRA ROWS, so that no method wins only because of the setup
  Marin at our risk level         his threshold set to the precision our rules reach on his validation slice
                                  (his own setting is 97%; ours has no target, so compare at the same risk too)
  Our rules, learned on Marin's fit slice only    the same learning tickets as his model

THREE WAYS TO COMBINE THEM (never a mixed pair: a Subcategory only next to its own Category)
  A  rules first, then the model  our pair when we propose a Category, else the model's pair
  B  check each other             our rule is filled in only when the model's best guess agrees; when they
                                  disagree, nothing is filled in and the agent gets the two as choices;
                                  no rule: the model's own value (its threshold)
  C  rules feed the model         Marin's same model, but its input also gets our engine's results as extra
                                  words (type, template, LVB/Own, kind of email, site); A and B are also run with C

DATA (--data). Run BOTH and report both:
  raw    the files CEVA sent (01 ticket xlsx + 02 Request/Action csv); Marin's input is made with our email reader
  clean  our cleaned dataset in folder 09 (data+mail.parquet), with its own email_body and email_subject columns
  <file> a parquet with the clean columns (only for the made-up test)

CAVEAT: Jul to Sep 2026 is not a sealed test for either side (both were tuned while looking at these months).
Confirm the winner on the next CEVA export with TEST_START set after 5 Oct 2026.

Run from the top folder of the repository (scikit-learn is part of the project):
  uv run python research/compare_rules_vs_words.py --data raw
  uv run python research/compare_rules_vs_words.py --data clean
Prints counts and percentages only, never ticket text. Also saves results_<data>.json next to this file.
"""

import argparse
import json
import re
import time
from pathlib import Path

import pandas as pd

from ceva_helper.core.pipeline import (
    classify,
    clean_email,
    norm_location,
    read_form,
    require_export_mode,
)
from ceva_helper.core.settings import DATA_DIR
from ceva_helper.fields import words_toolkit as marin  # Marin's toolkit, unchanged

HERE = Path(__file__).parent
DATA = DATA_DIR  # set with CEVA_DATA_DIR (see src/ceva_helper/core/settings.py)
LABELS_FROM = pd.Timestamp("2025-02-04")  # CEVA switched to the current label lists on 4 Feb 2025
TEST_START = pd.Timestamp("2026-07-01")
CAT, SUB, DATE = "Category", "Subcategory", "Date/time of creation"
T0 = time.time()


def say(msg):
    """Print a message with the seconds since the start."""
    print(f"[{time.time() - T0:5.0f} s] {msg}", flush=True)


# ---------------------------------------------------------------- 1. ONE dataset for both methods
def load(choice):
    """Load one dataset for both methods: raw files, the clean parquet or a given parquet."""
    if choice == "raw":
        t = pd.read_excel(
            DATA / "01 Tickets/2026-10-05 Logged tickets 2025-2026 (with Site).xlsx",
            sheet_name="first line call",
        ).drop_duplicates()
        t["Call Number"] = t["Call Number"].astype(str).str.strip()
        x = pd.read_csv(
            DATA
            / "02 Request and Action text/2026-10-03 Requests-actions 2025-2026 (anonymized, UTF-8).csv",
            dtype=str,
            keep_default_na=False,
            encoding="utf-8-sig",
        )
        x = x.rename(columns={"naam": "Call Number", "verzoek": "email"})[["Call Number", "email"]]
        x["Call Number"] = x["Call Number"].str.strip()
        df = t.merge(x, on="Call Number", how="inner", validate="one_to_one")
        parts = df["email"].map(clean_email)  # Marin's input made with our email reader
        df["email_body"] = parts.map(lambda p: p["body"])
        df["email_subject"] = parts.map(lambda p: p["subject"])
        source = "01 ticket xlsx (5 Oct) + 02 Request/Action csv (3 Oct)"
    else:
        path = (
            DATA / "09 Clean dataset (from 4 Feb 2025)/data+mail.parquet"
            if choice == "clean"
            else Path(choice)
        )
        df = pd.read_parquet(
            path, columns=["Call Number", DATE, CAT, SUB, "email", "email_body", "email_subject"]
        )
        source = path.name
        same = df["email_body"].fillna("") == df["email"].fillna("").map(
            lambda e: clean_email(e)["body"]
        )
        say(
            f"Check: the stored email_body equals our email reader's body on {int(same.sum())} of {len(df)} tickets"
        )
    df["created"] = pd.to_datetime(df[DATE])
    before = len(df)
    df = df[df["created"] >= LABELS_FROM].copy()
    say(f"Kept tickets from 4 Feb 2025: removed {before - len(df)} older tickets (old label lists)")
    df["body_missing"] = df["email_body"].isna()
    for c in ["email", "email_body", "email_subject"]:
        df[c] = df[c].fillna("")
    # stable sort on time, then Call Number: the same order on every computer (it decides Marin's 70/15 split)
    df = df.sort_values(["created", "Call Number"], kind="stable").reset_index(drop=True)
    return df, {"source": source, "rows_used": len(df)}


# ---------------------------------------------------------------- 2. our rules (the same logic as ceva-build, commands/build.py)
def learn(df, key, target, min_share=0.6, min_count=5):
    """Email value -> the TOPdesk value agents chose most often (only when it is clear enough)."""
    g = df.dropna(subset=[key, target]).groupby(key)[target]
    stats = pd.DataFrame(
        {
            "value": g.agg(lambda s: s.value_counts().index[0]),
            "share": g.agg(lambda s: s.value_counts(normalize=True).iloc[0]),
            "count": g.size(),
        }
    ).reset_index()
    stats = stats[(stats["share"] >= min_share) & (stats["count"] >= min_count)]
    return dict(zip(stats[key], stats["value"], strict=False))


def rules(learn_rows, predict_rows):
    """Learn our lookup tables on learn_rows and propose Category and Subcategory for predict_rows."""
    lk_cat, lk_sub = learn(learn_rows, "e_type", CAT), learn(learn_rows, "e_type", SUB)
    return pd.DataFrame(
        {
            "category": predict_rows["e_type"].map(lk_cat),
            "subcategory": predict_rows["e_type"].map(lk_sub),
        },
        index=predict_rows.index,
    )


# ---------------------------------------------------------------- 3. Marin's model (his functions and settings)
def marin_fill(pred, t_cat, t_sub, manual):
    """Keep the model's values only where its fill flags say to fill them in."""
    p = marin.apply_fill_flags(pred, t_cat, t_sub, manual)
    return pd.DataFrame(
        {
            "category": p["pred_category"].where(p["fill_category"]),
            "subcategory": p["pred_subcategory"].where(p["fill_subcategory"]),
        },
        index=pred.index,
    )


def marin_thresholds(pv, val, target_cat, target_sub):
    """Thresholds and kept-manual list on the validation slice, for given precision targets per field."""
    t_cat = marin.pick_threshold(
        pv["conf_category"].values, (pv["pred_category"] == val[CAT]).values, target=target_cat
    )
    mask = pv["pred_subcategory"].notna().values
    t_sub = marin.pick_threshold(
        pv["conf_subcategory"].values[mask],
        (pv["pred_subcategory"] == val[SUB]).values[mask],
        target=target_sub,
    )
    old_floor = marin.SUB_CLASS_MIN_PRECISION
    marin.SUB_CLASS_MIN_PRECISION = min(
        old_floor, target_sub
    )  # the per-subcategory floor follows the target
    manual, _ = marin.derive_manual_subs(pv, val[SUB], t_sub)
    marin.SUB_CLASS_MIN_PRECISION = old_floor
    return t_cat, t_sub, manual


# ---------------------------------------------------------------- 4. scores
def norm(s):
    """Lower case and strip a Series of values, so values can be compared."""
    return s.astype("string").str.lower().str.strip()


def same(a, b):
    """True where two Series hold the same value after norm(); missing counts as False."""
    return (norm(a) == norm(b)).fillna(False).astype(bool)


def score(has, right):
    """The four numbers for one field: proposed, right when proposed, right of all, wrong of all."""
    n = len(has)
    if n == 0:
        return {
            "proposed": None,
            "right_when_proposed": None,
            "right_of_all": None,
            "wrong_of_all": None,
            "n": 0,
        }
    return {
        "proposed": round(100 * has.sum() / n, 1),
        "right_when_proposed": round(100 * right.sum() / has.sum(), 1) if has.sum() else None,
        "right_of_all": round(100 * right.sum() / n, 1),
        "wrong_of_all": round(100 * (has & ~right).sum() / n, 1),
        "n": int(n),
    }


def scores(pred, truth, rows=None):
    """Category, Subcategory and the pair, optionally on a subset of rows."""
    if rows is not None:
        pred, truth = pred[rows], truth[rows]
    out = {}
    for field, col in [("category", CAT), ("subcategory", SUB)]:
        out[field] = score(pred[field].notna(), pred[field].notna() & same(pred[field], truth[col]))
    both = pred["category"].notna() & pred["subcategory"].notna()
    out["pair"] = score(
        both, both & same(pred["category"], truth[CAT]) & same(pred["subcategory"], truth[SUB])
    )
    return out


def rules_first(ours, model):
    """A. Rules first, then the model. Per ticket, never a mixed pair.

    Our pair when we propose a Category (the model may add the Subcategory only
    when its Category is the same as ours); otherwise the model's pair; if neither proposes a Category, our Subcategory.
    """
    ours_cat = ours["category"].notna()
    add_sub = ours_cat & ours["subcategory"].isna() & same(ours["category"], model["category"])
    cat = ours["category"].where(ours_cat, model["category"])
    sub = ours["subcategory"].where(
        ours_cat, model["subcategory"].where(model["category"].notna(), ours["subcategory"])
    )
    sub = sub.where(~add_sub, model["subcategory"])
    return pd.DataFrame({"category": cat, "subcategory": sub}, index=ours.index)


def check_each_other(ours, best, filled):
    """B. Our rule is filled in only when the model's BEST GUESS (before its threshold) agrees with it.

    When they disagree, nothing is filled in: the agent gets the two as choices.
    No rule: the model's own filled value (after its threshold). Never a mixed pair.
    """
    rule = ours["category"].notna()
    agree = rule & same(ours["category"], best["category"])
    cat = pd.Series(pd.NA, index=ours.index, dtype="object")
    sub = pd.Series(pd.NA, index=ours.index, dtype="object")
    cat[agree] = ours["category"][agree]
    cat[~rule] = filled["category"][~rule]
    rule_sub = agree & ours["subcategory"].notna() & same(ours["subcategory"], best["subcategory"])
    sub[rule_sub] = ours["subcategory"][rule_sub]
    model_sub = (
        agree
        & ours["subcategory"].isna()
        & filled["subcategory"].notna()
        & same(filled["category"], ours["category"])
    )
    sub[model_sub] = filled["subcategory"][model_sub]
    sub[~rule] = filled["subcategory"][~rule]
    two_choices = rule & ~agree
    return pd.DataFrame({"category": cat, "subcategory": sub}, index=ours.index), two_choices


# ---------------------------------------------------------------- 5. C: our engine's results as extra words for the model
def slug(x):
    """Turn a value into one lower-case word with only letters, digits and underscores."""
    return re.sub(r"[^a-z0-9]+", "_", str(x).lower()).strip("_") or "none"


def our_words(parts, form):
    """Only what our engine reads from the email itself (never a label), as words the model can learn from."""
    kind = classify(parts, form)
    loc = norm_location(form.get("location", {}).get("value", ""))
    return " ".join(
        [
            f"our_type_{slug(form.get('type', {}).get('value') or 'none')}",
            f"our_tpl_{slug(kind.get('template') or 'none')}",
            f"our_stream_{slug(kind.get('stream') or 'none')}",
            f"our_kind_{slug(kind.get('kind'))}",
            f"our_loc_{slug(loc or 'none')}",
        ]
    )


def model_run(fit, val, test, col, name):
    """Train Marin's model on the column `col`, predict the validation slice and the test tickets."""
    say(f"{name}: training on {len(fit)} tickets (a few minutes) ...")
    cat_model, sub_models = marin.fit_models(fit.assign(feat=fit[col]))
    pv = marin.predict(val.assign(feat=val[col]), cat_model, sub_models)
    pt = marin.predict(test.assign(feat=test[col]), cat_model, sub_models)
    best = pd.DataFrame(
        {"category": pt["pred_category"], "subcategory": pt["pred_subcategory"]}, index=pt.index
    )
    return pv, pt, best


# ---------------------------------------------------------------- 6. the test
def main():
    """Run the fair test, print the result table and save results_<data>.json."""
    # The exam trains on the export text, so it refuses to start in live text mode.
    require_export_mode("compare_rules_vs_words.py")
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="raw", help="raw | clean | <parquet file>")
    a = ap.parse_args()
    say(f"Loading the '{a.data}' data ...")
    df, info = load(a.data)
    say("Our engine reads every first email (type line, template, LVB/Own, kind, site) ...")
    parsed = df["email"].map(clean_email)
    forms = parsed.map(lambda p: read_form(p["body"]))
    df["e_type"] = forms.map(lambda f: f.get("type", {}).get("value", "").lower().strip() or None)
    df["our_words"] = [our_words(p, f) for p, f in zip(parsed, forms, strict=False)]

    learn_df = df[df["created"] < TEST_START]
    test = df[(df["created"] >= TEST_START) & df[CAT].notna() & df[SUB].notna()].copy()
    truth = test[[CAT, SUB]]
    m_learn = learn_df.dropna(subset=[CAT, SUB])
    m_learn = m_learn[~m_learn["body_missing"]].copy()  # Marin's own drops (his run_pipeline)
    m_learn["feat"] = marin.build_text(m_learn)
    m_learn = m_learn[m_learn["feat"].str.len() > 0]
    m_learn["feat_c"] = m_learn["feat"] + " " + m_learn["our_words"]
    test["feat"] = marin.build_text(test)
    test["feat_c"] = test["feat"] + " " + test["our_words"]
    cut = int(len(m_learn) * marin.SPLIT[0] / (marin.SPLIT[0] + marin.SPLIT[1]))
    fit, val = m_learn.iloc[:cut], m_learn.iloc[cut:]
    say(
        f"learn {len(learn_df)} tickets ({learn_df['created'].min():%d %b %Y} to {learn_df['created'].max():%d %b %Y}); "
        f"model fit {len(fit)} (to {fit['created'].max():%d %b %Y}) + threshold {len(val)}; "
        f"TEST {len(test)} ({test['created'].min():%d %b %Y} to {test['created'].max():%d %b %Y})"
    )

    # our rules, and their precision on the model's validation slice (= 'our risk level')
    ours = rules(learn_df, test)
    ours_fit = rules(fit, test)
    ours_val = rules(fit, val)
    val_prec = {
        f: (ours_val[f].notna() & same(ours_val[f], val[c])).sum()
        / max(ours_val[f].notna().sum(), 1)
        for f, c in [("category", CAT), ("subcategory", SUB)]
    }
    target = {k: round(float(v), 3) for k, v in val_prec.items()}

    # Marin's model (his input) and C (his model + our engine's words)
    models = {}
    for key, col, name in [
        ("marin", "feat", "Marin's model"),
        ("c", "feat_c", "C (Marin's model + our rule words)"),
    ]:
        pv, pt, best = model_run(fit, val, test, col, name)
        t97 = marin_thresholds(pv, val, marin.TARGET_PRECISION, marin.TARGET_PRECISION)
        tours = marin_thresholds(pv, val, target["category"], target["subcategory"])
        models[key] = {
            "best": best,
            "f97": marin_fill(pt, *t97),
            "fours": marin_fill(pt, *tours),
            "t97": t97,
            "tours": tours,
        }
    mm, cc = models["marin"], models["c"]
    b_marin, two_marin = check_each_other(ours, mm["best"], mm["f97"])
    b_c, two_c = check_each_other(ours, cc["best"], cc["f97"])

    has_type = test["e_type"].notna()
    rows = [
        ("SINGLE METHODS", "Our rules", scores(ours, truth)),
        ("SINGLE METHODS", "Marin's model (his 97% setting)", scores(mm["f97"], truth)),
        ("SINGLE METHODS", "Marin at our risk level", scores(mm["fours"], truth)),
        ("SINGLE METHODS", "C: Marin + our rule words (97%)", scores(cc["f97"], truth)),
        ("SINGLE METHODS", "C at our risk level", scores(cc["fours"], truth)),
        (
            "COMBINATIONS",
            "A: rules first, then Marin (97%)",
            scores(rules_first(ours, mm["f97"]), truth),
        ),
        ("COMBINATIONS", "B: rules and Marin check each other", scores(b_marin, truth)),
        (
            "COMBINATIONS",
            "A with C: rules first, then C (97%)",
            scores(rules_first(ours, cc["f97"]), truth),
        ),
        ("COMBINATIONS", "B with C: rules and C check each other", scores(b_c, truth)),
        ("FAIRNESS CHECK", "Our rules, learned on the model's fit slice", scores(ours_fit, truth)),
        ("BY EMAIL TYPE", "Our rules, emails WITH a Type line", scores(ours, truth, has_type)),
        (
            "BY EMAIL TYPE",
            "Marin (97%), emails WITH a Type line",
            scores(mm["f97"], truth, has_type),
        ),
        (
            "BY EMAIL TYPE",
            "Marin (97%), emails WITHOUT a Type line",
            scores(mm["f97"], truth, ~has_type),
        ),
        (
            "BY EMAIL TYPE",
            "C (97%), emails WITHOUT a Type line",
            scores(cc["f97"], truth, ~has_type),
        ),
    ]
    choices = {}
    for name, two, best in [("B", two_marin, mm["best"]), ("B with C", two_c, cc["best"])]:
        right_in_two = two & (
            same(ours["category"], truth[CAT]) | same(best["category"], truth[CAT])
        )
        choices[name] = {
            "two_choices": int(two.sum()),
            "right_answer_among_the_two": int(right_in_two.sum()),
        }
    h2h = {}
    for f, c in [("category", CAT), ("subcategory", SUB)]:
        both = ours[f].notna() & mm["f97"][f].notna()
        dis = both & ~same(ours[f], mm["f97"][f])
        h2h[f] = {
            "both_propose": int(both.sum()),
            "disagree": int(dis.sum()),
            "ours_right_when_disagree": int((dis & same(ours[f], truth[c])).sum()),
            "marin_right_when_disagree": int((dis & same(mm["f97"][f], truth[c])).sum()),
        }

    def fmt(x):
        return "n/a" if x is None else f"{x}%"

    print("\n" + "=" * 104)
    print(
        f"RESULT on the SAME {len(test)} test tickets ('{a.data}' data: {info['source']}). "
        f"{int(has_type.sum())} of them have a 'Type verzoek' line."
    )
    print("=" * 104)
    for field in ["category", "subcategory", "pair"]:
        title = {
            "category": "CATEGORY",
            "subcategory": "SUBCATEGORY",
            "pair": "CATEGORY + SUBCATEGORY TOGETHER (both right = a fully pre-filled ticket)",
        }[field]
        print(f"\n{title}")
        print(
            f"  {'method':46s} {'proposed':>9} {'right when proposed':>20} {'right of all':>13} {'wrong of all':>13}"
        )
        section = None
        for sec, name, s in rows:
            if sec != section:
                print(f"  -- {sec.lower()}")
                section = sec
            v = s[field]
            print(
                f"  {name:46s} {fmt(v['proposed']):>9} {fmt(v['right_when_proposed']):>20} "
                f"{fmt(v['right_of_all']):>13} {fmt(v['wrong_of_all']):>13}"
            )
        if field in h2h:
            h = h2h[field]
            print(
                f"  Our rules and Marin (97%) both propose on {h['both_propose']} tickets and disagree on {h['disagree']}: "
                f"ours right {h['ours_right_when_disagree']}, Marin right {h['marin_right_when_disagree']}."
            )
    for name, ch in choices.items():
        print(
            f"\n{name}: on {ch['two_choices']} tickets the rule and the model disagree on the Category, so nothing is "
            f"filled in and the agent gets the two as choices; the right answer is one of the two on "
            f"{ch['right_answer_among_the_two']} of them."
        )
    print(
        f"\nOur precision on the model's validation slice: category {100 * val_prec['category']:.1f}%, "
        f"subcategory {100 * val_prec['subcategory']:.1f}% = the targets for 'at our risk level'."
    )
    for key, label in [("marin", "Marin"), ("c", "C")]:
        t97, tours = models[key]["t97"], models[key]["tours"]
        print(
            f"{label} thresholds: 97% setting t_cat={t97[0]}, t_sub={t97[1]}, kept manual {len(t97[2])}; "
            f"our risk level t_cat={tours[0]}, t_sub={tours[1]}, kept manual {len(tours[2])}. "
            "(None = the target cannot be reached, so that field stays empty.)"
        )

    result = {
        "data": a.data,
        **info,
        "learn_tickets": len(learn_df),
        "model_fit": len(fit),
        "model_threshold": len(val),
        "test_tickets": len(test),
        "test_with_type_line": int(has_type.sum()),
        "our_validation_precision": {k: round(float(v), 4) for k, v in val_prec.items()},
        "thresholds": {
            k: {"97": models[k]["t97"][:2], "our_level": models[k]["tours"][:2]} for k in models
        },
        "methods": {f"{sec}: {name}": s for sec, name, s in rows},
        "two_choices": choices,
        "head_to_head": h2h,
    }
    name = a.data if a.data in ("raw", "clean") else Path(a.data).stem
    out = HERE / f"results_{name}.json"
    out.write_text(json.dumps(result, indent=2, default=str), encoding="utf-8")
    say(f"Saved {out.name} (counts and percentages only).")


if __name__ == "__main__":
    main()

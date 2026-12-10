"""Train the Category / Subcategory models for the helper and test them (see field_model.py and ensemble.py).

Run once, AFTER ceva-build (and again after every new export), in the code folder (the one with pyproject.toml):
    uv run ceva-build
    uv run ceva-train                # words model + meaning model (Ollama must run)
    uv run ceva-train --words-only   # the words model only (no Ollama needed)

It reads the simulated TOPdesk (folder 10, read-only), learns ONLY from tickets created from 4 Feb 2025 (CEVA's
current label lists) to the day before the replay period, and then scores the helper on the replay tickets it never
saw: our rules alone, our rules + the words model (B with C), and our rules + the ensemble of the words model and
the meaning model. The numbers should equal the rows of our two comparison scripts (not in this package), run on the same data.
The meaning model needs Ollama with the embedding model pulled (settings.EMBED_MODEL, default qwen3-embedding:4b). The vectors
are cached per ticket in folder 10 (embeddings_<model>_c.npz): the first run embeds every email (about 20 minutes
on a laptop GPU), later runs take about a minute.
Saves field_model.joblib in folder 10 (local and git-ignored: the models are learned from ticket text).
Prints counts and percentages only, never ticket text.
The three --min-* options exist ONLY for the made-up test (tiny data); never change them on real data.
"""

import argparse
import sqlite3
import sys
import time
from pathlib import Path

import joblib
import pandas as pd
import sklearn

from ceva_helper.core.pipeline import (
    classify,
    clean_email,
    propose_fields,
    read_form,
    require_export_mode,
)
from ceva_helper.core.settings import EMBED_MODEL, SIM_DIR, embed_model_ok, local_ollama_only
from ceva_helper.fields import ensemble as ens
from ceva_helper.fields.field_model import (
    CAT,
    SUB,
    FieldModel,
    check_each_other,
    embed_texts,
    features,
    slug,
    toolkit,
)

SIM = SIM_DIR  # the simulated TOPdesk folder; set with CEVA_DATA_DIR (see settings.py)
LABELS_FROM = pd.Timestamp("2025-02-04")  # CEVA's current label lists start on 4 Feb 2025
T0 = time.time()


def say(msg):
    """Print a message with the seconds since the start."""
    print(f"[{time.time() - T0:5.0f} s] {msg}", flush=True)


def read_only(path):
    """Open a SQLite file read-only (never create or change it). Stops with a clear message if it is missing."""
    if not path.exists():
        sys.exit(f"{path} not found: run ceva-build first (or check --sim).")
    return sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)


def learn(df, key, target, min_share=0.6, min_count=5):
    """The same rule learning as ceva-build (commands/build.py), to check that the helper store is up to date."""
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


def score(final, truth):
    """final: list of (category, subcategory) proposals or None; truth: DataFrame with Category, Subcategory."""

    def eq(a, b):
        return str(a).lower().strip() == str(b).lower().strip()

    counts = {"Category": [0, 0], "Subcategory": [0, 0], "Category + Subcategory": [0, 0]}
    for (c, s), (tc, ts) in zip(final, truth[[CAT, SUB]].itertuples(index=False), strict=False):
        for name, v, t in [("Category", c, tc), ("Subcategory", s, ts)]:
            if v is not None:
                counts[name][0] += 1
                counts[name][1] += eq(v, t)
        if c is not None and s is not None:
            counts["Category + Subcategory"][0] += 1
            counts["Category + Subcategory"][1] += eq(c, tc) and eq(s, ts)
    n = len(truth)
    return {
        k: {
            "proposed": round(100 * h / n, 1),
            "right_when_proposed": round(100 * r / h, 1) if h else None,
            "right_of_all": round(100 * r / n, 1),
            "wrong_of_all": round(100 * (h - r) / n, 1),
        }
        for k, (h, r) in counts.items()
    }


def combine(test, parts, forms, lookups, guesses):
    """Our rule proposals and the models' guesses through check_each_other, one test ticket at a time.

    Returns the final (category, subcategory) per ticket and the counts of the two-choice cases.
    """
    final, cat_choices, right_in, sub_only = [], 0, 0, 0
    for i in test.index:
        props = propose_fields(forms[i], classify(parts[i], forms[i]), lookups)
        new, choices = check_each_other(props, guesses.loc[i])
        final.append((new.get(CAT, (None,))[0], new.get(SUB, (None,))[0]))
        if CAT in choices:
            cat_choices += 1
            right_in += any(
                str(c).lower().strip() == str(test.at[i, CAT]).lower().strip() for c in choices[CAT]
            )
        elif SUB in choices:
            sub_only += 1
    return final, {
        "two_choices": cat_choices,
        "right_answer_in_two_choices": right_in,
        "subcategory_choice_only": sub_only,
    }


def main(argv=None):
    """Train the models, score them on the replay tickets and save the bundle in folder 10 (ceva-train)."""
    ap = argparse.ArgumentParser(
        prog="ceva-train",
        description=(
            "Train the Category and Subcategory models on the simulated TOPdesk (folder 10, made "
            "by ceva-build), score them on the replay tickets and save field_model.joblib in folder 10."
        ),
    )
    ap.add_argument(
        "--sim", default=str(SIM), help="folder of the simulated TOPdesk (default: folder 10)"
    )
    ap.add_argument(
        "--words-only",
        action="store_true",
        help="train only the words model (no Ollama needed)",
    )
    ap.add_argument(
        "--embed-model", default=EMBED_MODEL, help="embedding model in Ollama for the meaning model"
    )
    ap.add_argument(
        "--min-support", type=int, default=toolkit.MIN_SUPPORT, help="made-up test only"
    )
    ap.add_argument(
        "--min-sub-train", type=int, default=toolkit.MIN_SUB_TRAIN, help="made-up test only"
    )
    ap.add_argument(
        "--sub-min-support",
        type=int,
        default=toolkit.SUB_CLASS_MIN_SUPPORT,
        help="made-up test only",
    )
    a = ap.parse_args(argv)
    # The models learn from the export text, so training refuses to start in live text mode.
    require_export_mode("ceva-train")
    if not a.words_only:
        # The helper embeds with the 8 Nov settings only (no prefix, 2,000 characters, num_ctx 2048), the
        # same way when it trains and when the page embeds a ticket. Our comparison script can test other
        # meaning models with other settings, but those are not wired into the helper yet, so the helper
        # trains with bge-m3 or with Qwen3-Embedding (decision 0012; it needs no prefix for this use).
        if not embed_model_ok(a.embed_model):
            sys.exit(
                f"The helper trains its meaning model with bge-m3 or Qwen3-Embedding only, not "
                f"{a.embed_model}: the settings of other meaning models are not wired into the helper "
                "yet. Leave CEVA_EMBED_MODEL empty (qwen3-embedding:4b), set it to another Qwen3-Embedding "
                "size (:0.6b, :8b) or to bge-m3, or train with --words-only."
            )
        local_ollama_only()  # the email text goes to Ollama: only on this laptop, never through a proxy
    sim = Path(a.sim)
    toolkit.MIN_SUB_TRAIN = a.min_sub_train
    toolkit.SUB_CLASS_MIN_SUPPORT = a.sub_min_support

    say("Reading the simulated TOPdesk and the helper store (read-only) ...")
    with read_only(sim / "simulated_topdesk.sqlite") as db:
        inc = pd.read_sql(
            'SELECT "Call Number", "Date/time of creation", "Category", "Subcategory", request '
            "FROM incidents",
            db,
        )
    with read_only(sim / "helper_store.sqlite") as db:
        # S608: the table name comes from the fixed list below, never from input.
        lk = {
            name: pd.read_sql(f"SELECT * FROM lookup_{name}", db)  # noqa: S608
            for name in ["category", "subcategory", "site"]
        }
        settings = pd.read_sql("SELECT * FROM settings", db).iloc[0]
    lookups = {k: dict(zip(v.iloc[:, 0], v["value"], strict=False)) for k, v in lk.items()}
    train_end, test_start = (
        pd.Timestamp(settings["train_end"]),
        pd.Timestamp(settings["test_start"]),
    )
    if train_end > test_start:
        sys.exit(
            "train_end is after test_start: the model would learn from replay tickets. Fix the build settings."
        )

    inc["created"] = pd.to_datetime(inc["Date/time of creation"])
    # stable sort on time, then Call Number: the same order on every computer (it decides the 70/15 split)
    inc = (
        inc[inc["created"] >= LABELS_FROM]
        .sort_values(["created", "Call Number"], kind="stable")
        .reset_index(drop=True)
    )
    say(f"Reading every first email ({len(inc)} tickets) ...")
    inc["request"] = inc["request"].fillna("")
    parts = inc["request"].map(clean_email)
    forms = parts.map(lambda p: read_form(p["body"]))
    inc["e_type"] = forms.map(lambda f: f.get("type", {}).get("value", "").lower().strip() or None)

    # the rules in the helper store must be learned from the same window as the model
    window = inc[inc["created"] < train_end]
    for name, col in [("category", CAT), ("subcategory", SUB)]:
        if learn(window, "e_type", col) != lookups[name]:
            sys.exit(
                f"The {name} rules in the helper store were learned from another window. "
                "Run ceva-build again first, then ceva-train."
            )

    learn_df = inc[(inc["created"] < train_end) & inc[CAT].notna() & inc[SUB].notna()].copy()
    learn_df["feat"] = features(list(parts[learn_df.index]), list(forms[learn_df.index])).values
    learn_df = learn_df[learn_df["feat"].str.len() > 0]
    cut = int(
        len(learn_df) * toolkit.SPLIT[0] / (toolkit.SPLIT[0] + toolkit.SPLIT[1])
    )  # the toolkit's 70 : 15 inside "learn"
    fit, val = learn_df.iloc[:cut], learn_df.iloc[cut:]
    if fit.empty or val.empty:
        sys.exit("Not enough labelled tickets before train_end to train and set the threshold.")

    # ---- 1. the words model, with our engine's words (C)
    say(
        f"Words model: training on {len(fit)} tickets ({fit['created'].min():%d %b %Y} to {fit['created'].max():%d %b %Y}), "
        f"97% line on {len(val)} (to {val['created'].max():%d %b %Y}) ..."
    )
    cat_model, sub_models = toolkit.fit_models(fit)
    pv = toolkit.predict(val, cat_model, sub_models)
    t_cat, t_sub, manual = ens.thresholds(pv, val, a.min_support)
    bundle = {
        "cat": cat_model,
        "sub": sub_models,
        "t_cat": t_cat,
        "t_sub": t_sub,
        "manual": manual,
        "sklearn_version": sklearn.__version__,
        "trained_on": len(fit),
        "threshold_on": len(val),
        "learned_until": str(val["created"].max().date()),
        "train_end": str(train_end.date()),
        "test_start": str(test_start.date()),
        "target_precision": toolkit.TARGET_PRECISION,
    }
    say(
        f"Words model lines (97% precision on the validation slice): category {t_cat}, subcategory {t_sub}; "
        f"{len(manual)} subcategory pair(s) kept manual"
    )

    # ---- 2. the meaning model (embeddings) and the ensemble's own lines
    vecs = None
    if not a.words_only:
        model = a.embed_model
        cache = ens.VectorCache(sim / f"embeddings_{slug(model)}_c.npz", model)
        try:
            vecs = cache.get(inc["Call Number"], embed_texts(list(parts), list(forms)), say=say)
        except OSError as error:
            sys.exit(
                f"Ollama ({model}) is not reachable ({type(error).__name__}): start Ollama and pull the model, "
                "or run with --words-only."
            )
        except ValueError as error:  # the cache file holds the vectors of another model
            sys.exit(str(error))
        say(f"Meaning model: training the calibrated logistic regression on {len(fit)} vectors ...")
        cat_e, subs_e = ens.fit_vectors(vecs[fit.index.values], fit, a.min_sub_train)
        pv_x = ens.predict_ensemble(
            val, vecs[val.index.values], cat_model, sub_models, cat_e, subs_e
        )
        t_cat_x, t_sub_x, manual_x = ens.thresholds(pv_x, val, a.min_support)
        bundle["embed"] = {
            "model": model,
            "vector_size": int(vecs.shape[1]),
            "cat": cat_e,
            "sub": subs_e,
            "t_cat": t_cat_x,
            "t_sub": t_sub_x,
            "manual": manual_x,
        }
        say(
            f"Ensemble lines (97% precision on the validation slice): category {t_cat_x}, subcategory {t_sub_x}; "
            f"{len(manual_x)} subcategory pair(s) kept manual"
        )

    # ---- 3. score the helper on the replay tickets it never saw
    test = inc[(inc["created"] >= test_start) & inc[CAT].notna() & inc[SUB].notna()]
    if test.empty:
        sys.exit("No labelled tickets from test_start on: nothing to score.")
    say(
        f"Scoring on {len(test)} unseen tickets ({test['created'].min():%d %b %Y} to {test['created'].max():%d %b %Y}) ..."
    )
    t_parts, t_forms = list(parts[test.index]), list(forms[test.index])
    rules_only = []
    for i in test.index:
        props = propose_fields(forms[i], classify(parts[i], forms[i]), lookups)
        rules_only.append((props.get(CAT, (None,))[0], props.get(SUB, (None,))[0]))
    scores = {"Our rules alone": score(rules_only, test)}
    two = {}
    words_bundle = {k: v for k, v in bundle.items() if k != "embed"}
    guesses_w = FieldModel(words_bundle).guess_many(t_parts, t_forms, index=test.index)
    final_w, two["Rules + words model (B with C)"] = combine(test, parts, forms, lookups, guesses_w)
    scores["Rules + words model (B with C)"] = score(final_w, test)
    if vecs is not None:
        guesses_x = FieldModel(bundle).guess_many(
            t_parts, t_forms, index=test.index, vectors=vecs[test.index.values]
        )
        name_x = "Rules + words + meaning (B with ensemble)"
        final_x, two[name_x] = combine(test, parts, forms, lookups, guesses_x)
        scores[name_x] = score(final_x, test)
    active = list(scores)[-1]  # the method the helper will use with this bundle
    bundle["scores"] = {
        "test_tickets": len(test),
        "test_from": str(test["created"].min().date()),
        "test_to": str(test["created"].max().date()),
        "methods": scores,
        "two_choices_by_method": two,
        **two[
            active
        ],  # two_choices, right_answer_in_two_choices, subcategory_choice_only of the active method
        "active_method": active,
    }

    out = sim / "field_model.joblib"
    tmp = out.with_suffix(".tmp")
    joblib.dump(bundle, tmp)  # a temporary file first, so a broken run never leaves half a model
    tmp.replace(out)
    print("\n" + "=" * 100)
    print(f"Helper on {len(test)} unseen tickets  (percent of all of them)")
    print("=" * 100)
    for field in ["Category", "Subcategory", "Category + Subcategory"]:
        print(f"\n{field}")
        print(
            f"  {'method':44s} {'proposed':>9} {'right when proposed':>20} {'right of all':>13} {'wrong of all':>13}"
        )
        for name, s in scores.items():
            v = s[field]
            rwp = "n/a" if v["right_when_proposed"] is None else f"{v['right_when_proposed']}%"
            print(
                f"  {name:44s} {v['proposed']:>8}% {rwp:>20} {v['right_of_all']:>12}% {v['wrong_of_all']:>12}%"
            )
    for name, t in two.items():
        print(
            f"\n{name}: rule and model disagree on the Category on {t['two_choices']} tickets (two choices for the "
            f"agent); the right answer is one of the two on {t['right_answer_in_two_choices']}. "
            f"Only the Subcategory to choose: {t['subcategory_choice_only']} tickets."
        )
    say(
        f"Saved {out} (stays in the data folder; treat it like the data). The helper will use: {active}."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())

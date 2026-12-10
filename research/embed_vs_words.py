"""The exam of the meaning model and the ensemble, against our rules and Marin's words model, on the same tickets.

THE QUESTION
  Marin's model sees words and word pairs (TF-IDF). An embedding model turns the whole email into a meaning
  vector. Does the same logistic regression on meaning vectors beat it, and do the two together beat both?

THE SAME EXAM AS compare_rules_vs_words.py
  learn = tickets from 4 Feb 2025 to 30 Jun 2026; the models fit on the oldest 70/85 of them and pick their
  97% line on the newest 15/85 (validation). test = tickets from 1 Jul 2026 with both labels.
  Same four numbers per method (proposed, right when proposed, right of all, wrong of all), plus macro F1
  for the Category, on the whole test set and on the emails WITH and WITHOUT a "Type verzoek" line.

THE MODELS (shared with the helper through ceva_helper.fields.ensemble, so the helper and the exam agree)
  words      Marin's model; with --with-our-words it also gets our engine's five words (C), as in the helper.
  meaning    any embedding model pulled in the local Ollama (default settings.EMBED_MODEL, Qwen3-Embedding); the text is the subject + the
             cleaned body of the first email cut at 2,000 characters, plus our five words with --with-our-words.
             Nothing leaves the laptop. Vectors are cached per ticket in the data folder (git-ignored).
  ensemble   the two models' chances averaged (--ensemble), with their own 97% line.
  B          our rule and a model check each other (the helper's combination), for every model above.

RUN (from the top folder of the repository; Ollama must be running)
  uv run python research/embed_vs_words.py --data raw --model bge-m3 --with-our-words --ensemble   (the old model)
  uv run python research/embed_vs_words.py --data raw --model qwen3-embedding:4b --with-our-words --ensemble
  uv run python research/embed_vs_words.py --data <made-up parquet> --min-support 5 --min-sub-train 5 --sub-min-support 3
The three --min-* options exist ONLY for the made-up test (tiny data); never change them on real data.

OUTPUT
  Prints counts and percentages only. Saves results_embed_<model>[_c]_<data>.json next to this file (counts
  only) and one row per test ticket in the data folder (Call Numbers inside: local only, never in git).
"""

import argparse
import json
import time
from pathlib import Path

import pandas as pd
from sklearn.metrics import f1_score

# the fair-test helpers (load, rules, score, check_each_other): the file next to this one in research/
import compare_rules_vs_words as cmp
from ceva_helper.core.settings import DATA_DIR, EMBED_MODEL
from ceva_helper.fields import ensemble as ens

HERE = Path(__file__).parent
marin = cmp.marin  # Marin's toolkit (already imported by cmp)
CAT, SUB = cmp.CAT, cmp.SUB


def macro_f1(filled, truth):
    """Macro F1 over the real classes; an empty proposal counts as a miss, never as a wrong answer."""
    labels = sorted(cmp.norm(truth).dropna().unique())
    pred = cmp.norm(filled).fillna("(empty)")
    return round(
        100 * f1_score(cmp.norm(truth), pred, labels=labels, average="macro", zero_division=0), 1
    )


def best_of(pred, index):
    """The models' best guess (before the line) as a category / subcategory frame."""
    return pd.DataFrame(
        {"category": pred["pred_category"], "subcategory": pred["pred_subcategory"]}, index=index
    )


def main():
    """Run the exam: our rules, Marin's words model, the meaning model, the ensemble, and B for each."""
    # The exam trains on the export text, so it refuses to start in live text mode.
    cmp.require_export_mode("embed_vs_words.py")
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="raw", help="raw | clean | <parquet file>")
    ap.add_argument("--model", default=EMBED_MODEL, help="embedding model name in Ollama")
    ap.add_argument("--no-words", action="store_true", help="skip Marin's words model (faster)")
    ap.add_argument(
        "--with-our-words",
        action="store_true",
        help="give both models our engine's words (type, template, stream, kind, site), as the helper does (C)",
    )
    ap.add_argument(
        "--ensemble",
        action="store_true",
        help="also test words + meaning voting together (needs the words model)",
    )
    ap.add_argument("--min-support", type=int, default=marin.MIN_SUPPORT, help="made-up test only")
    ap.add_argument(
        "--min-sub-train", type=int, default=marin.MIN_SUB_TRAIN, help="made-up test only"
    )
    ap.add_argument(
        "--sub-min-support", type=int, default=marin.SUB_CLASS_MIN_SUPPORT, help="made-up test only"
    )
    a = ap.parse_args()
    if a.ensemble and a.no_words:
        ap.error("--ensemble needs the words model: drop --no-words")
    marin.MIN_SUB_TRAIN = a.min_sub_train
    marin.SUB_CLASS_MIN_SUPPORT = a.sub_min_support

    cmp.say(f"Loading the '{a.data}' data ...")
    df, info = cmp.load(a.data)
    out_dir = (
        DATA_DIR / "10 Simulated TOPdesk (Plan B)"
        if a.data in ("raw", "clean")
        else Path(a.data).parent
    )
    slug = cmp.slug(a.model)
    tag = "_c" if a.with_our_words else ""
    plus = " + our words" if a.with_our_words else ""
    emb_name = f"Embeddings {a.model}{plus}"
    words_name = f"Marin's words model{plus}"

    cmp.say("Our engine reads every first email (type line) ...")
    parsed = df["email"].map(cmp.clean_email)
    forms = parsed.map(lambda p: cmp.read_form(p["body"]))
    df["e_type"] = forms.map(lambda f: f.get("type", {}).get("value", "").lower().strip() or None)
    df["our_words"] = [cmp.our_words(p, f) for p, f in zip(parsed, forms, strict=False)]

    # the same split as compare_rules_vs_words.py
    learn_df = df[df["created"] < cmp.TEST_START]
    test = df[(df["created"] >= cmp.TEST_START) & df[CAT].notna() & df[SUB].notna()].copy()
    truth = test[[CAT, SUB]]
    m_learn = learn_df.dropna(subset=[CAT, SUB])
    m_learn = m_learn[~m_learn["body_missing"]].copy()
    m_learn["feat"] = marin.build_text(m_learn)
    m_learn = m_learn[m_learn["feat"].str.len() > 0]
    test["feat"] = marin.build_text(test)
    if a.with_our_words:  # C: the words model reads our five words too, exactly as in the helper
        m_learn["feat"] = m_learn["feat"] + " " + m_learn["our_words"]
        test["feat"] = test["feat"] + " " + test["our_words"]
    cut = int(len(m_learn) * marin.SPLIT[0] / (marin.SPLIT[0] + marin.SPLIT[1]))
    fit, val = m_learn.iloc[:cut], m_learn.iloc[cut:]
    cmp.say(
        f"learn {len(learn_df)} tickets; model fit {len(fit)} + validation {len(val)}; TEST {len(test)} "
        f"({test['created'].min():%d %b %Y} to {test['created'].max():%d %b %Y})"
    )

    # our rules (the comparison point everybody knows)
    ours = cmp.rules(learn_df, test)

    # Marin's words model, same split (optional), and B with it
    rows, filled_w, b_w, two_w, cat_w, subs_w = [], None, None, None, None, None
    if not a.no_words:
        cmp.say(f"{words_name}: training on {len(fit)} tickets (a few minutes) ...")
        cat_w, subs_w = marin.fit_models(fit)
        pv_w, pt_w = marin.predict(val, cat_w, subs_w), marin.predict(test, cat_w, subs_w)
        filled_w = cmp.marin_fill(pt_w, *ens.thresholds(pv_w, val, a.min_support))
        b_w, two_w = cmp.check_each_other(ours, best_of(pt_w, test.index), filled_w)

    # meaning vectors: embed every ticket once (cached per ticket), then slice
    texts = [
        ens.embed_text({"subject": s, "body": b}, w if a.with_our_words else None)
        for s, b, w in zip(df["email_subject"], df["email_body"], df["our_words"], strict=False)
    ]
    cache = ens.VectorCache(out_dir / f"embeddings_{slug}{tag}.npz", a.model)
    cmp.say(f"{a.model}: meaning vectors for {len(df)} emails (Ollama, local) ...")
    vecs = cache.get(df["Call Number"], texts, say=cmp.say)
    cmp.say(f"{a.model}: training the calibrated logistic regression on {len(fit)} vectors ...")
    cat_e, subs_e = ens.fit_vectors(vecs[fit.index.values], fit, a.min_sub_train)
    pv_e = ens.predict_vectors(vecs[val.index.values], val.index, cat_e, subs_e)
    pt_e = ens.predict_vectors(vecs[test.index.values], test.index, cat_e, subs_e)
    t_cat, t_sub, manual = ens.thresholds(pv_e, val, a.min_support)
    filled_e = cmp.marin_fill(pt_e, t_cat, t_sub, manual)
    b_e, two_e = cmp.check_each_other(ours, best_of(pt_e, test.index), filled_e)

    # ensemble: the words model and the meaning model vote together (average of their chances)
    pt_x = filled_x = b_x = two_x = None
    lines_x = None
    if a.ensemble:
        cmp.say("Ensemble: words and meaning vote together ...")
        pv_x = ens.predict_ensemble(val, vecs[val.index.values], cat_w, subs_w, cat_e, subs_e)
        pt_x = ens.predict_ensemble(test, vecs[test.index.values], cat_w, subs_w, cat_e, subs_e)
        lines_x = ens.thresholds(pv_x, val, a.min_support)
        filled_x = cmp.marin_fill(pt_x, *lines_x)
        b_x, two_x = cmp.check_each_other(ours, best_of(pt_x, test.index), filled_x)

    has_type = test["e_type"].notna()
    rows.append(("SINGLE METHODS", "Our rules", cmp.scores(ours, truth)))
    if filled_w is not None:
        rows.append(("SINGLE METHODS", f"{words_name} (97%)", cmp.scores(filled_w, truth)))
    rows.append(("SINGLE METHODS", f"{emb_name} + LR (97%)", cmp.scores(filled_e, truth)))
    if filled_x is not None:
        rows.append(
            ("SINGLE METHODS", "Ensemble words + meaning (97%)", cmp.scores(filled_x, truth))
        )
    if b_w is not None:
        rows.append(
            ("COMBINATIONS", "B: rules and words model check each other", cmp.scores(b_w, truth))
        )
    rows.append(
        (
            "COMBINATIONS",
            f"B: rules and embeddings ({a.model}{tag}) check each other",
            cmp.scores(b_e, truth),
        )
    )
    if b_x is not None:
        rows.append(
            ("COMBINATIONS", "B: rules and ensemble check each other", cmp.scores(b_x, truth))
        )
    by_type = []
    if filled_x is not None:
        by_type.append(("Ensemble", filled_x))
    if filled_w is not None:
        by_type.append(("Words", filled_w))
    by_type.append(("Embeddings", filled_e))
    for label, filled in by_type:
        rows.append(
            (
                "BY EMAIL TYPE",
                f"{label} (97%), emails WITH a Type line",
                cmp.scores(filled, truth, has_type),
            )
        )
        rows.append(
            (
                "BY EMAIL TYPE",
                f"{label} (97%), emails WITHOUT a Type line",
                cmp.scores(filled, truth, ~has_type),
            )
        )

    f1 = {
        "Our rules": macro_f1(ours["category"], truth[CAT]),
        emb_name: macro_f1(filled_e["category"], truth[CAT]),
        "B rules + embeddings": macro_f1(b_e["category"], truth[CAT]),
    }
    if filled_w is not None:
        f1[words_name] = macro_f1(filled_w["category"], truth[CAT])
        f1["B rules + words model"] = macro_f1(b_w["category"], truth[CAT])
    if filled_x is not None:
        f1["Ensemble words + meaning"] = macro_f1(filled_x["category"], truth[CAT])
        f1["B rules + ensemble"] = macro_f1(b_x["category"], truth[CAT])

    def fmt(v):
        return "-" if v is None else f"{v:.1f}"

    for field in ["category", "subcategory", "pair"]:
        print(f"\n=== {field.upper()}  (percent of the test tickets in the row's group)")
        print(
            f"  {'method':56s} {'proposed':>9} {'right when proposed':>20} {'right of all':>13} {'wrong of all':>13} {'n':>6}"
        )
        for _sec, name, s in rows:
            v = s[field]
            print(
                f"  {name:56s} {fmt(v['proposed']):>9} {fmt(v['right_when_proposed']):>20} "
                f"{fmt(v['right_of_all']):>13} {fmt(v['wrong_of_all']):>13} {v['n']:>6}"
            )
    print("\n=== CATEGORY macro F1 (empty = miss):", json.dumps(f1))

    def two_choice_counts(two, best):
        """How often rule and model disagree on the Category, and how often the right answer is one of the two."""
        if two is None:
            return None
        right = two & (cmp.same(ours["category"], truth[CAT]) | cmp.same(best, truth[CAT]))
        return {"two_choices": int(two.sum()), "right_answer_among_the_two": int(right.sum())}

    two_counts = {
        "words model": two_choice_counts(
            two_w, pt_w["pred_category"] if two_w is not None else None
        ),
        "embeddings": two_choice_counts(two_e, pt_e["pred_category"]),
        "ensemble": two_choice_counts(two_x, pt_x["pred_category"] if two_x is not None else None),
    }
    for name, t in two_counts.items():
        if t is not None:
            print(
                f"B: rule and {name} disagree on the Category on {t['two_choices']} tickets; "
                f"the right answer is one of the two on {t['right_answer_among_the_two']}"
            )
    print(
        f"97% lines ({a.model}): category {t_cat}, subcategory {t_sub}; subcategories kept manual: {len(manual)}"
    )
    if lines_x is not None:
        print(
            f"97% lines (ensemble): category {lines_x[0]}, subcategory {lines_x[1]}; subcategories kept manual: {len(lines_x[2])}"
        )

    result = {
        "data": a.data,
        "model": a.model,
        "with_our_words": a.with_our_words,
        "vector_size": int(vecs.shape[1]),
        **info,
        "learn_tickets": len(learn_df),
        "model_fit": len(fit),
        "model_threshold": len(val),
        "test_tickets": len(test),
        "test_with_type_line": int(has_type.sum()),
        "thresholds": {
            "category": t_cat,
            "subcategory": t_sub,
            "manual_subcategories": len(manual),
        },
        "thresholds_ensemble": None
        if lines_x is None
        else {
            "category": lines_x[0],
            "subcategory": lines_x[1],
            "manual_subcategories": len(lines_x[2]),
        },
        "methods": {f"{sec}: {name}": s for sec, name, s in rows},
        "category_macro_f1": f1,
        "two_choices": two_counts["embeddings"],  # kept for older readers of this file
        "two_choices_by_model": two_counts,
    }
    out = (
        HERE
        / f"results_embed_{slug}{tag}_{Path(a.data).stem if a.data not in ('raw', 'clean') else a.data}.json"
    )
    out.write_text(json.dumps(result, indent=2, default=str), encoding="utf-8")
    cmp.say(f"Saved {out.name} (counts and percentages only).")

    per_ticket = pd.DataFrame(
        {
            "Call Number": test["Call Number"],
            "has_type_line": has_type,
            "truth_category": truth[CAT],
            "truth_subcategory": truth[SUB],
            "rules_category": ours["category"],
            "rules_subcategory": ours["subcategory"],
            "embed_best_category": pt_e["pred_category"],
            "embed_conf_category": pt_e["conf_category"].round(3),
            "embed_filled_category": filled_e["category"],
            "embed_best_subcategory": pt_e["pred_subcategory"],
            "embed_conf_subcategory": pt_e["conf_subcategory"].round(3),
            "embed_filled_subcategory": filled_e["subcategory"],
            "b_category": b_e["category"],
            "b_subcategory": b_e["subcategory"],
        }
    )
    if filled_w is not None:
        per_ticket["words_best_category"] = pt_w["pred_category"]
        per_ticket["words_filled_category"] = filled_w["category"]
        per_ticket["words_filled_subcategory"] = filled_w["subcategory"]
        per_ticket["b_words_category"] = b_w["category"]
        per_ticket["b_words_subcategory"] = b_w["subcategory"]
    if filled_x is not None:
        per_ticket["ensemble_best_category"] = pt_x["pred_category"]
        per_ticket["ensemble_conf_category"] = pt_x["conf_category"].round(3)
        per_ticket["ensemble_filled_category"] = filled_x["category"]
        per_ticket["ensemble_filled_subcategory"] = filled_x["subcategory"]
        per_ticket["b_ensemble_category"] = b_x["category"]
        per_ticket["b_ensemble_subcategory"] = b_x["subcategory"]
    pt_path = out_dir / f"per_ticket_embed_{slug}{tag}.csv"
    per_ticket.to_csv(pt_path, index=False)
    cmp.say(
        f"Saved one row per test ticket to {pt_path} (LOCAL ONLY: Call Numbers inside). Done in {time.time() - cmp.T0:.0f} s."
    )


if __name__ == "__main__":
    main()

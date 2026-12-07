"""Make a DEMO run history in research/evaluation/demo/ so the dashboard can be seen before real runs exist.

EVERYTHING HERE IS MADE UP. The tickets are random draws over CEVA's label names (no ticket, no
text, no Call Number), the "helper" is a coin that is right, wrong or empty at a set rate, and the
runs are scored by the real scoring code (run_evaluation.record_run). Every run_id starts with
DEMO-, every version starts with demo-, and the dashboard shows a banner when it reads this folder.
Never copy these files into the real history (research/evaluation/runs.csv and friends).

RUN (from the top folder of the repository)
  uv run python research/evaluation/make_demo_history.py
The folder is rebuilt from scratch every time.
"""

import shutil

import numpy as np
import pandas as pd

import run_evaluation as ev
from ceva_helper.commands import monitor

DEMO_DIR = ev.HERE / "demo"
# (Category, Subcategory, share of tickets): label names only, shares invented for the demo
PAIRS = [
    ("1. Voorraadcheck", "Informatievoorziening", 0.22),
    ("1. Voorraadcheck", "Correctie verzoek", 0.10),
    ("1. Voorraadcheck", "Omstickerverzoek", 0.04),
    ("1. Voorraadcheck", "Owner omzetten", 0.03),
    ("2. Receiving", "Missende items", 0.20),
    ("2. Receiving", "Surplus", 0.06),
    ("2. Receiving", "Rode/gele kaart", 0.05),
    ("3. Dimensiescanner", "Hermetingsverzoek", 0.08),
    ("4. Outbound", "Informatievoorziening", 0.06),
    ("5. Retouren", "NCO", 0.06),
    ("5. Retouren", "URO", 0.03),
    ("6. Algemeen", "Diverse vragen bol.", 0.07),
]
# (date, method, model, rules, P(right | filled) cat/sub, P(empty) cat/sub, notes)
RUNS = [
    ("2026-10-20", "rules", "demo-none", "demo-rules-1", (0.95, 0.90), (0.55, 0.70), "rules only"),
    (
        "2026-10-27",
        "helper_words",
        "demo-words-1",
        "demo-rules-1",
        (0.93, 0.85),
        (0.10, 0.35),
        "words model",
    ),
    (
        "2026-11-08",
        "helper_ensemble",
        "demo-ensemble-1",
        "demo-rules-1",
        (0.96, 0.90),
        (0.05, 0.25),
        "ensemble",
    ),
    (
        "2026-11-16",
        "helper_ensemble",
        "demo-ensemble-1",
        "demo-rules-2",
        (0.97, 0.92),
        (0.04, 0.23),
        "new rules",
    ),
]


def made_up_predictions(rng, n, right, empty):
    """Random tickets over PAIRS and a made-up helper that is right/wrong/empty at the given rates."""
    shares = np.array([p[2] for p in PAIRS])
    truth = [PAIRS[i] for i in rng.choice(len(PAIRS), size=n, p=shares / shares.sum())]
    cols = {"truth_category": [t[0] for t in truth], "truth_subcategory": [t[1] for t in truth]}
    for level, k in (("category", 0), ("subcategory", 1)):
        names = sorted({p[k] for p in PAIRS})
        pred = []
        for t in truth:
            u = rng.random()
            if u < empty[k]:
                pred.append("")
            elif rng.random() < right[k]:
                pred.append(t[k])
            else:
                pred.append(rng.choice([x for x in names if x != t[k]]))
        cols[f"pred_{level}"] = pred
    return pd.DataFrame(cols)


def made_up_weeks(rng, weeks=14, shift_from=12):
    """Made-up tickets per week for the monitor; from week shift_from on, Retouren triples.

    The helper's confidence is a made-up number too, and it drops in the shifted weeks.
    """
    cats = sorted({p[0] for p in PAIRS})
    base = np.array([sum(p[2] for p in PAIRS if p[0] == c) for c in cats])
    frames = []
    for i in range(weeks):
        monday = pd.Timestamp("2026-08-31") + pd.Timedelta(weeks=i)
        shares = base.copy()
        if i >= shift_from:
            shares[cats.index("5. Retouren")] *= 3
        n = int(rng.integers(440, 520))
        conf = rng.normal(0.90 if i < shift_from else 0.84, 0.06, n).clip(0, 1)
        frames.append(
            pd.DataFrame(
                {
                    "created": monday + pd.to_timedelta(rng.integers(0, 7 * 24, n), unit="h"),
                    "category": rng.choice(cats, size=n, p=shares / shares.sum()),
                    "unknown_type": rng.random(n) < 0.04,
                    "confidence": conf,
                    "above": conf >= 0.567,
                    "sent_to_agent": rng.random(n) < (0.05 if i < shift_from else 0.12),
                }
            )
        )
    return pd.concat(frames, ignore_index=True)


def main() -> None:
    """Rebuild research/evaluation/demo/ with the made-up runs and made-up monitored weeks."""
    shutil.rmtree(DEMO_DIR, ignore_errors=True)
    rng = np.random.default_rng(7)
    for day, method, model, rules, right, empty, notes in RUNS:
        run_id = f"DEMO-{day}-{method}"
        preds = made_up_predictions(rng, 2000, right, empty).rename(
            columns=dict(zip(ev.METHODS["generic"], ev.METHODS[method], strict=True))
        )
        ev.record_run(
            preds,
            method=method,
            run_id=run_id,
            run_date=day,
            versions={
                "model_version": model,
                "prompt_version": rules,
                "test_set_version": "demo-test-1",
            },
            thresholds={"category": None if method == "rules" else 0.57, "subcategory": None},
            notes=f"DEMO, made up: {notes} ({method})",
            commit="demo",
            out_dir=DEMO_DIR,
        )
    # the real monitor on made-up weeks: reference = the first 8 weeks, a shift in the last two
    signals, alerts = monitor.monitor(
        made_up_weeks(rng),
        reference=(pd.Timestamp("2026-08-31"), pd.Timestamp("2026-10-26")),
        line=0.567,
        ran_on="demo",
    )
    monitor.record(DEMO_DIR, signals, alerts)
    print(
        f"Made {len(RUNS)} DEMO runs and {len({r['run_date'] for r in signals})} DEMO monitored "
        f"weeks with {len(alerts)} flags (made up, not real results) in {DEMO_DIR}"
    )


if __name__ == "__main__":
    main()

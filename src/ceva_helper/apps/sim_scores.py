"""F1 scoring for the "Results on unseen tickets" page of ceva-app.

Micro F1 (on the tickets the helper filled, and with an empty field counted as a miss), coverage
and per-class precision/recall/F1: the same scoring rules as the evaluation dashboard.
"""

import pandas as pd
from sklearn.metrics import f1_score, precision_recall_fscore_support

EMPTY = "(empty)"  # stands in for an empty field while scoring; never a class of its own
LEVELS = {"category": "Category", "subcategory": "Subcategory"}


def _clean_text(value) -> str | None:
    """Collapse spaces and return None for missing or empty strings."""
    if value is None or pd.isna(value):
        return None
    cleaned = " ".join(str(value).split())
    return cleaned or None


def normalize_labels(frame: pd.DataFrame) -> pd.DataFrame:
    """Normalise whitespace and match predicted label casing to saved TOPdesk labels."""
    out = frame.copy()
    for col in out.columns:
        out[col] = out[col].map(_clean_text).astype("string")
    for level in LEVELS:
        saved = out[f"truth_{level}"].dropna()
        spelling = {name.casefold(): name for name in saved}
        out[f"pred_{level}"] = out[f"pred_{level}"].map(
            lambda value, s=spelling: s.get(value.casefold(), value), na_action="ignore"
        )
    return out


def score_level(truth: pd.Series, pred: pd.Series) -> tuple[dict, list[dict]]:
    """Micro F1 (both variants), coverage and per-class scores for one level.

    Args:
        truth: The true label of every scored ticket (no NA).
        pred: The helper's label, NA where it left the field empty.

    Returns:
        (numbers, per_class): Overall numbers dict and one dict per class.
    """
    truth = truth.reset_index(drop=True)
    pred = pred.reset_index(drop=True)
    filled = pred.notna()
    classes = sorted(set(truth) | set(pred[filled]))
    pred_or_empty = pred.fillna(EMPTY)

    covered = (
        float(f1_score(truth[filled], pred[filled], average="micro"))
        if filled.any()
        else float("nan")
    )
    incl = float(f1_score(truth, pred_or_empty, labels=classes, average="micro", zero_division=0))
    p, r, f, s = precision_recall_fscore_support(
        truth, pred_or_empty, labels=classes, zero_division=0
    )
    numbers = {
        "n_covered": int(filled.sum()),
        "coverage": float(filled.mean()) if len(truth) else float("nan"),
        "micro_f1": covered,
        "micro_f1_incl_abstain": incl,
    }
    per_class = [
        {
            "class_name": cls,
            "precision": float(p[i]),
            "recall": float(r[i]),
            "f1": float(f[i]),
            "support": int(s[i]),
        }
        for i, cls in enumerate(classes)
    ]
    return numbers, per_class


def score_predictions(frame: pd.DataFrame) -> tuple[int, dict]:
    """Coverage over all tickets; micro F1 and per-class scores over the tickets with a saved label.

    Each level is scored on the tickets that have a saved label for that level, so a ticket with
    only a Category still counts for the Category. The helper's proposals per class are counted
    over all tickets, so they can be shown while no saved label exists yet.

    Returns:
        (n_both, levels): the number of tickets with both saved labels, and per level a dict with
        coverage, numbers (None without saved labels), classes, n_saved and proposed (a list of
        {class_name, proposed}, most proposed first).
    """
    normed = normalize_labels(frame)
    both = normed.dropna(subset=["truth_category", "truth_subcategory"])
    out = {}
    for level in LEVELS:
        saved = normed.dropna(subset=[f"truth_{level}"])
        coverage = float(normed[f"pred_{level}"].notna().mean()) if len(normed) else float("nan")
        numbers, classes = (None, [])
        if not saved.empty:
            numbers, classes = score_level(saved[f"truth_{level}"], saved[f"pred_{level}"])
        counts = normed[f"pred_{level}"].dropna().value_counts()
        out[level] = {
            "coverage": coverage,
            "numbers": numbers,
            "classes": classes,
            "n_saved": len(saved),
            "proposed": [{"class_name": name, "proposed": int(n)} for name, n in counts.items()],
        }
    return len(both), out

"""Score one saved set of Category and Subcategory predictions and add it to the run history.

WHAT IT DOES
  Reads one predictions file (one row per test ticket) and computes, with scikit-learn, micro F1 and
  per-class precision, recall, F1 and support for the Category and the Subcategory. Then it appends
  ONE row to runs.csv and one row per level x class to class_metrics.csv. Old rows are never
  rewritten, and the run is refused when its run_id already exists or a version field is empty.

THE PREDICTIONS FILE (either of two formats)
  1. per_ticket_embed_<model>.csv from research/embed_vs_words.py: --method picks the column pair.
  2. Any CSV with the columns truth_category, truth_subcategory, pred_category, pred_subcategory
     (--method generic). This is the interface any future model writes to.
  An empty prediction means the helper left the field empty (below its 97% line, a pair kept
  manual, or rule and model disagree), so the agent fills it in. That is an abstention.
  Call Numbers and text in the file are read but NEVER written: the history holds counts only.

THE SCORING RULES (docs/dashboard/views.md explains the choice)
  covered F1      micro F1 on the tickets the helper filled. With one label per ticket this equals
                  the share right on those tickets. The headline number.
  incl. abstain   micro F1 on all tickets: an empty field is a miss (it lowers recall) but never a
                  wrong answer (it does not lower precision). Same rule as macro_f1 in
                  research/embed_vs_words.py. It is NOT the plain share right of all tickets.
  per class       precision over the tickets filled with the class; recall over all tickets that
                  truly have it (an empty field is a miss); support = tickets that truly have it.
  Subcategory     scored on its own, by name, whatever the Category says. A name that sits under two
                  Categories (Informatievoorziening) is one class.
  Tickets without a true Category or a true Subcategory are left out of the run.
  Every label must be in research/ceva_glossary.py (the list of CEVA's label names).

RUN (from the top folder of the repository)
  uv run python research/evaluation/run_evaluation.py --predictions <per_ticket file> --method helper_ensemble
      --model-version "words+bge-m3 ensemble, build 2026-11-08" --prompt-version "rules 2026-11-16"
      --test-set-version "export 2026-10-05, test from 2026-07-01"
      --threshold-category 0.567 --threshold-subcategory 0.628 --notes "what changed"
"""

import argparse
import csv
import importlib.util
import subprocess
import sys
from datetime import date
from pathlib import Path

import pandas as pd
from sklearn.metrics import f1_score, precision_recall_fscore_support

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]  # the top folder of the repository
GLOSSARY = ROOT / "research" / "ceva_glossary.py"
EMPTY = "(empty)"  # stands in for an empty field while scoring; never a class of its own

TRUTH = ("truth_category", "truth_subcategory")
# --method -> the two prediction columns it reads (names as embed_vs_words.py writes them)
METHODS = {
    "rules": ("rules_category", "rules_subcategory"),
    "words": ("words_filled_category", "words_filled_subcategory"),
    "embed": ("embed_filled_category", "embed_filled_subcategory"),
    "ensemble": ("ensemble_filled_category", "ensemble_filled_subcategory"),
    "helper_words": ("b_words_category", "b_words_subcategory"),
    "helper_embed": ("b_category", "b_subcategory"),
    "helper_ensemble": ("b_ensemble_category", "b_ensemble_subcategory"),
    "generic": ("pred_category", "pred_subcategory"),
}
LEVELS = ("category", "subcategory")
VERSION_FIELDS = ("model_version", "prompt_version", "test_set_version")

RUN_COLUMNS = [
    "run_id",
    "run_date",
    "method",
    "model_version",
    "prompt_version",
    "test_set_version",
    "threshold_category",
    "threshold_subcategory",
    "n_tickets",
    "n_covered_category",
    "n_covered_subcategory",
    "coverage_category",
    "coverage_subcategory",
    "micro_f1_category",
    "micro_f1_subcategory",
    "micro_f1_category_incl_abstain",
    "micro_f1_subcategory_incl_abstain",
    "git_commit",
    "notes",
]
CLASS_COLUMNS = ["run_id", "level", "class_name", "precision", "recall", "f1", "support"]
MONITORING_COLUMNS = ["run_id", "run_date", "signal_name", "value"]
FILES = {
    "runs.csv": RUN_COLUMNS,
    "class_metrics.csv": CLASS_COLUMNS,
    "monitoring.csv": MONITORING_COLUMNS,
}


class EvaluationError(ValueError):
    """A run that must not enter the history (bad input, empty version, duplicate run_id)."""


def known_labels() -> dict[str, dict[str, str]]:
    """CEVA's label names per level, from research/ceva_glossary.py: lower-case name -> name."""
    spec = importlib.util.spec_from_file_location("ceva_glossary", GLOSSARY)
    glossary = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(glossary)
    return {
        "category": {k.casefold(): k for k in glossary.CATEGORY},
        "subcategory": {k.casefold(): k for k in glossary.SUBCATEGORY},
    }


def clean(values: pd.Series, level: str, labels: dict) -> pd.Series:
    """Strip the values, make empty cells NA and spell every label as the glossary does.

    Raises:
        EvaluationError: a value is not a known label of this level.
    """
    s = values.astype("string").str.strip().replace("", pd.NA)
    unknown = sorted({v for v in s.dropna() if v.casefold() not in labels[level]})
    if unknown:
        raise EvaluationError(
            f"{level} labels not in research/ceva_glossary.py: {unknown}. "
            "Fix the file, or add the new label to the glossary if CEVA really introduced it."
        )
    return s.map(lambda v: labels[level][v.casefold()], na_action="ignore")


def score_level(truth: pd.Series, pred: pd.Series) -> tuple[dict, list[dict]]:
    """Micro F1 (both variants), coverage and per-class scores for one level.

    Args:
        truth: the true label of every ticket (no NA).
        pred: the helper's label, NA where it left the field empty.

    Returns:
        The run-level numbers and one dict per class (precision, recall, f1, support).
    """
    truth = truth.reset_index(drop=True)
    pred = pred.reset_index(drop=True)
    filled = pred.notna()
    classes = sorted(set(truth) | set(pred[filled]))
    pred_or_empty = pred.fillna(EMPTY)

    covered = (
        f1_score(truth[filled], pred[filled], average="micro") if filled.any() else float("nan")
    )
    incl = f1_score(truth, pred_or_empty, labels=classes, average="micro", zero_division=0)
    p, r, f, s = precision_recall_fscore_support(
        truth, pred_or_empty, labels=classes, zero_division=0
    )
    numbers = {
        "n_covered": int(filled.sum()),
        "coverage": filled.mean(),
        "micro_f1": covered,
        "micro_f1_incl_abstain": incl,
    }
    per_class = [
        {"class_name": c, "precision": p[i], "recall": r[i], "f1": f[i], "support": int(s[i])}
        for i, c in enumerate(classes)
    ]
    return numbers, per_class


def evaluate(predictions: pd.DataFrame, method: str) -> tuple[dict, list[dict]]:
    """Score a predictions table with the columns of --method.

    Returns:
        The run-level numbers (keys as in RUN_COLUMNS) and the class rows (level, class, scores).

    Raises:
        EvaluationError: unknown method, missing columns, unknown labels or no ticket to score.
    """
    if method not in METHODS:
        raise EvaluationError(f"unknown method {method!r}; choose from {sorted(METHODS)}")
    needed = [*TRUTH, *METHODS[method]]
    missing = [c for c in needed if c not in predictions.columns]
    if missing:
        raise EvaluationError(f"the predictions file has no column(s) {missing} for {method}")

    labels = known_labels()
    data = pd.DataFrame(
        {
            f"{kind}_{level}": clean(predictions[col], level, labels)
            for kind, cols in (("truth", TRUTH), ("pred", METHODS[method]))
            for level, col in zip(LEVELS, cols, strict=True)
        }
    )
    data = data.dropna(subset=["truth_category", "truth_subcategory"])
    if data.empty:
        raise EvaluationError("no ticket has both a true Category and a true Subcategory")

    numbers = {"n_tickets": len(data)}
    class_rows = []
    for level in LEVELS:
        n, per_class = score_level(data[f"truth_{level}"], data[f"pred_{level}"])
        numbers[f"n_covered_{level}"] = n["n_covered"]
        numbers[f"coverage_{level}"] = n["coverage"]
        numbers[f"micro_f1_{level}"] = n["micro_f1"]
        numbers[f"micro_f1_{level}_incl_abstain"] = n["micro_f1_incl_abstain"]
        class_rows += [{"level": level, **row} for row in per_class]
    return numbers, class_rows


def read_rows(path: Path, columns: list[str]) -> list[dict]:
    """The rows of one history file; an absent or empty file has none.

    Raises:
        EvaluationError: the file's header is not the documented schema.
    """
    if not path.exists() or path.stat().st_size == 0:
        return []
    with path.open(newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        if reader.fieldnames != columns:
            raise EvaluationError(f"{path.name} does not have the documented columns {columns}")
        return list(reader)


def append_rows(path: Path, columns: list[str], rows: list[dict]) -> None:
    """Append rows to a history file (header first if the file is new). Never rewrites a row."""
    new = not path.exists() or path.stat().st_size == 0
    with path.open("a", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=columns, extrasaction="raise")
        if new:
            writer.writeheader()
        writer.writerows(rows)


def make_history(out_dir: Path) -> None:
    """Create the three history files with only their header, where they do not exist yet."""
    out_dir.mkdir(parents=True, exist_ok=True)
    for name, columns in FILES.items():
        if not (out_dir / name).exists():
            append_rows(out_dir / name, columns, [])


def git_commit() -> str:
    """The short commit hash of the code, with -dirty when files are changed but not committed."""
    try:
        run = {"cwd": ROOT, "capture_output": True, "text": True, "check": True}
        head = subprocess.run(["git", "rev-parse", "--short", "HEAD"], **run).stdout.strip()  # noqa: S603, S607
        dirty = subprocess.run(["git", "status", "--porcelain"], **run).stdout.strip()  # noqa: S603, S607
    except (OSError, subprocess.CalledProcessError):
        return "unknown"
    return f"{head}-dirty" if dirty else head


def _fmt(value) -> str:
    """Numbers with 4 decimals, empty for a missing number, the rest as text."""
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return ""
    if isinstance(value, float):
        return f"{value:.4f}"
    return str(value)


def record_run(
    predictions: pd.DataFrame,
    *,
    method: str,
    run_id: str,
    run_date: str,
    versions: dict[str, str],
    thresholds: dict[str, float | None],
    notes: str,
    commit: str,
    out_dir: Path,
) -> dict:
    """Validate, score and append one run to the history in out_dir.

    Returns:
        The runs.csv row that was written.

    Raises:
        EvaluationError: an empty version field, a run_id already in runs.csv, or bad predictions.
    """
    empty = [k for k in VERSION_FIELDS if not str(versions.get(k) or "").strip()]
    if empty:
        raise EvaluationError(f"every run needs its versions; empty: {empty}")
    if not run_id.strip():
        raise EvaluationError("the run needs a run_id")
    make_history(out_dir)
    known = {r["run_id"] for r in read_rows(out_dir / "runs.csv", RUN_COLUMNS)}
    if run_id in known:
        raise EvaluationError(f"run_id {run_id!r} is already in runs.csv; history is append-only")
    read_rows(out_dir / "class_metrics.csv", CLASS_COLUMNS)  # header check before writing

    numbers, class_rows = evaluate(predictions, method)
    run = {
        "run_id": run_id,
        "run_date": run_date,
        "method": method,
        **{k: versions[k].strip() for k in VERSION_FIELDS},
        "threshold_category": thresholds.get("category"),
        "threshold_subcategory": thresholds.get("subcategory"),
        **numbers,
        "git_commit": commit,
        "notes": notes,
    }
    run = {k: _fmt(run[k]) for k in RUN_COLUMNS}
    append_rows(
        out_dir / "class_metrics.csv",
        CLASS_COLUMNS,
        [{k: _fmt(v) for k, v in {"run_id": run_id, **row}.items()} for row in class_rows],
    )
    append_rows(out_dir / "runs.csv", RUN_COLUMNS, [run])
    return run


def main(argv: list[str] | None = None) -> None:
    """Command line: score one predictions file and add it to the history."""
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--predictions", required=True, type=Path, help="per-ticket CSV")
    ap.add_argument("--method", required=True, choices=sorted(METHODS))
    ap.add_argument("--model-version", required=True, help="which model build made the predictions")
    ap.add_argument(
        "--prompt-version",
        required=True,
        help="no LLM prompt here: the rules build (learned_rules.json made_on) the method used",
    )
    ap.add_argument("--test-set-version", required=True, help="export file + test start date")
    ap.add_argument("--threshold-category", type=float, help="the run's 97%% line, if it has one")
    ap.add_argument("--threshold-subcategory", type=float)
    ap.add_argument("--run-id", help="default: <today>_<method>")
    ap.add_argument("--notes", default="", help="what changed since the previous run")
    ap.add_argument("--out-dir", type=Path, default=HERE, help="folder of the history CSVs")
    a = ap.parse_args(argv)

    today = date.today().isoformat()
    try:
        run = record_run(
            pd.read_csv(a.predictions, dtype=str, keep_default_na=False),
            method=a.method,
            run_id=a.run_id or f"{today}_{a.method}",
            run_date=today,
            versions={
                "model_version": a.model_version,
                "prompt_version": a.prompt_version,
                "test_set_version": a.test_set_version,
            },
            thresholds={"category": a.threshold_category, "subcategory": a.threshold_subcategory},
            notes=a.notes,
            commit=git_commit(),
            out_dir=a.out_dir,
        )
    except EvaluationError as e:
        sys.exit(f"Not recorded: {e}")
    print(f"Recorded run {run['run_id']} in {a.out_dir} (counts and scores only):")
    for k in RUN_COLUMNS[8:17]:
        print(f"  {k:36s} {run[k]}")


if __name__ == "__main__":
    main()

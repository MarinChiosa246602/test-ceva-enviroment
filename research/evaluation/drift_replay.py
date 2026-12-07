"""Prove the monitor's alert fires: replay a past period as it was, then on a copy with one Category shifted.

WHAT IT DOES
  1. Replays the period as it is: ceva-monitor on the simulated TOPdesk, into <out>/original.
     This is the control, and it should cross no limit (exit code 0).
  2. Copies folder 10 (simulated TOPdesk, helper store, field model) to <out>/shifted_data and, in
     the COPY only, repeats every ticket of one Category created from --shift-from, so that
     Category's share and the volume go up the way a surge of one kind of request would.
  3. Runs ceva-monitor on the copy, into <out>/shifted. The alert must fire (exit code 2).
  The original data folder is only read. The histories in <out> hold counts and shares only.

RUN (from the top folder of the repository, after ceva-build and ceva-train on that data)
  uv run python research/evaluation/drift_replay.py --out <a scratch folder> --category Returns
  Made-up data: uv run ceva-made-up-data --tickets 20000, then ceva-build and ceva-train --words-only.
"""

import argparse
import shutil
import sqlite3
import sys
from pathlib import Path

import pandas as pd

from ceva_helper.commands import monitor
from ceva_helper.core.settings import SIM_DIR

FILES = ("simulated_topdesk.sqlite", "helper_store.sqlite", "field_model.joblib")


def shift_copy(sim, target, category, shift_from, factor):
    """Copy folder 10 to target and repeat the tickets of category from shift_from (factor x).

    Returns:
        How many tickets were added to the copy.
    """
    target.mkdir(parents=True, exist_ok=True)
    for name in FILES:
        if (sim / name).exists():
            shutil.copy2(sim / name, target / name)
    with sqlite3.connect(target / "simulated_topdesk.sqlite") as db:
        inc = pd.read_sql("SELECT * FROM incidents", db)
        created = pd.to_datetime(inc["Date/time of creation"])
        picked = inc[(inc["Category"] == category) & (created >= pd.Timestamp(shift_from))]
        if picked.empty:
            raise SystemExit(f"no ticket of Category {category!r} from {shift_from} in {sim}")
        extra = [
            picked.assign(**{"Call Number": picked["Call Number"] + f"-copy{i}"})
            for i in range(1, factor)
        ]
        pd.concat([inc, *extra]).to_sql("incidents", db, if_exists="replace", index=False)
    return sum(len(e) for e in extra)


def main(argv=None):
    """Run the control replay and the shifted copy; exit 0 only when the control is quiet and the copy alerts."""
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    ap.add_argument("--sim", type=Path, default=SIM_DIR, help="folder 10 of the data folder")
    ap.add_argument("--out", type=Path, required=True, help="scratch folder for the two histories")
    ap.add_argument("--category", default="Returns", help="the Category to shift")
    ap.add_argument("--shift-from", default="2026-09-07", help="first day of the shifted weeks")
    ap.add_argument(
        "--factor", type=int, default=4, help="each ticket of it then counts this often"
    )
    ap.add_argument("--words-only", action="store_true", help="pass --words-only to the monitor")
    a = ap.parse_args(argv)

    # Never delete what this script did not make: --out must be new or empty, and the only
    # folder it removes is the copy it made itself.
    if a.out.exists() and any(a.out.iterdir()):
        sys.exit(f"{a.out} is not empty: give a new or empty scratch folder")
    common = ["--words-only"] if a.words_only else []
    print("== 1. The past period as it was (control)")
    control = monitor.main(["--sim", str(a.sim), "--out-dir", str(a.out / "original"), *common])
    print(f"== 2. Copy with {a.category} x{a.factor} from {a.shift_from}")
    copy = a.out / "shifted_data"
    try:
        added = shift_copy(a.sim, copy, a.category, a.shift_from, a.factor)
        print(f"   {added} tickets added to the copy")
        print("== 3. The shifted copy")
        shifted = monitor.main(["--sim", str(copy), "--out-dir", str(a.out / "shifted"), *common])
    finally:
        shutil.rmtree(copy, ignore_errors=True)  # the copy holds ticket text: never leave it
    ok = control == 0 and shifted == 2
    print(
        f"\nControl exit code {control} (want 0), shifted exit code {shifted} (want 2): "
        + ("PASS, the alert fires on the shift only." if ok else "FAIL")
    )
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())

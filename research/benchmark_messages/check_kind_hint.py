"""Counts-only check of the kind-first run (26 Nov 2026): is the hint the limit?

Reads the same 200 tickets as the benchmark, builds the same hint table from the learn tickets, and reads what
qwen3-4b-kind wrote. Prints counts only: no ticket text, no Call Numbers.

Run from the top folder of the repository, after the 26 Nov run (it reads that run's drafts):
  uv run python research/benchmark_messages/check_kind_hint.py
It needs folder 11 as we made it from CEVA's export; the made-up folder 11 of ceva-made-up-data
only holds the draft examples, so this check cannot run on made-up data.
"""

import argparse
import json
from collections import Counter

from ceva_helper.core.settings import DATA_DIR

# contestants.py, run_benchmark.py and scores.py are the files next to this one
from contestants import KindHints
from run_benchmark import load_real
from scores import ask_kinds

RUN_DIR = DATA_DIR / "13 Message benchmark" / "real_2026-11-26_kind"


def main(argv=None):
    """Count, ticket by ticket, how the hint and Qwen's chosen kind compare with the agent's ask."""
    # no options: --help prints what the check reads and stops before it reads anything
    argparse.ArgumentParser(
        description=f"{__doc__.splitlines()[0]} Reads {RUN_DIR} and folder 11; prints counts only."
    ).parse_args(argv)
    # ---- 1. the same 200 tickets, and the same hint table as in the run
    items, frame = load_real(200, 42)
    learn = frame[frame["split"] == "learn"]
    hints = KindHints(learn[["Subcategory", "request_type", "site", "first_msg_masked"]])
    # ---- 2. what qwen3-4b-kind wrote for each ticket
    drafts = {}
    with (RUN_DIR / "drafts_qwen3_4b_kind.jsonl").open(encoding="utf-8") as f:
        for line in f:
            if line.strip():
                rec = json.loads(line)
                drafts[rec["id"]] = rec
    # ---- 3. count, ticket by ticket
    count = Counter()
    missed = Counter()  # the agent's kind, on the tickets where the sentence missed it
    for it in items:
        rec = drafts[it["id"]]
        agent = it["label_kinds"][0] if it["label_kinds"] else None
        hint_text = hints.hint(it["subcategory"], it["request_type"], it["site"])
        hint = hint_text.split(" ")[0] if hint_text else None
        chosen = rec.get("kind")
        sentence = ask_kinds(rec.get("raw") or "") if rec.get("draft") else None

        count["tickets"] += 1
        count["with a hint"] += hint is not None
        if hint and chosen:
            count["hint and a chosen kind"] += 1
            count["chose the hint"] += chosen == hint
        if chosen and sentence is not None:
            count["safe with a chosen kind"] += 1
            count["sentence asks the chosen kind"] += chosen in sentence
        if agent is None:
            continue  # the agent's ask has no keyword: not scored, as in the benchmark
        count["labelled"] += 1
        count["hint right"] += hint == agent
        count["chosen kind right"] += chosen == agent
        if hint and chosen and chosen != hint:
            count["left the hint"] += 1
            count["left the hint, Qwen right"] += chosen == agent
            count["left the hint, hint was right"] += hint == agent
        if sentence is not None:
            count["labelled safe"] += 1
            count["sentence right"] += agent in sentence
            if agent not in sentence:
                missed[agent] += 1

    # ---- 4. print counts only
    def share(part, whole):
        """'x of y (z%)' from two counters."""
        if not count[whole]:
            return f"{count[part]} of 0"
        return f"{count[part]} of {count[whole]} ({100 * count[part] / count[whole]:.1f}%)"

    print("tickets               :", count["tickets"])
    print("hint available        :", share("with a hint", "tickets"))
    print("Qwen chose the hint   :", share("chose the hint", "hint and a chosen kind"))
    print(
        "sentence = its choice :", share("sentence asks the chosen kind", "safe with a chosen kind")
    )
    print()
    print("On the labelled tickets (the agent's ask has a keyword):")
    print("hint alone right      :", share("hint right", "labelled"))
    print("Qwen's choice right   :", share("chosen kind right", "labelled"))
    print("sentence right        :", share("sentence right", "labelled safe"), "(safe drafts only)")
    print(
        "Qwen left the hint    :",
        count["left the hint"],
        "times; then Qwen right",
        count["left the hint, Qwen right"],
        "and the hint right",
        count["left the hint, hint was right"],
    )
    print()
    print("Misses by the agent's kind (safe drafts):")
    for kind, n in missed.most_common():
        print(f"  {kind:<20} {n}")


if __name__ == "__main__":
    main()

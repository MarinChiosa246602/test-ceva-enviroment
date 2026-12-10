"""The message benchmark: how good is the drafted first message to the warehouse colleague?

Same tickets, same masked email, same subcategory, same examples and temperature 0 for every contestant; the
answer key is the message the agent really sent. Plan and definitions: CEVA_SSA_Message_Benchmark_Plan_2026-11-08.md.

RUN (from the top folder of the repository; Ollama running on 127.0.0.1; nothing leaves the laptop)
  made-up smoke test (no CEVA data):
    uv run python research/benchmark_messages/run_benchmark.py --data made_up --contestants rules qwen3-4b
  real test tickets of folder 11 (locally, by the person who holds the data):
    uv run python research/benchmark_messages/run_benchmark.py --data real --limit 500 --contestants rules typical qwen3-4b
  add a model:  --contestants rules typical qwen3-4b ministral-3-8b gemma-4-e4b   (pull them in Ollama first)
  Qwen3-8B:     --contestants rules qwen3-8b          (Ollama tag, pull it first)
                CEVA_DRAFT_BACKEND=vllm  --contestants rules qwen3-8b-vllm   (a local vLLM server, decision 0008;
                qwen3-8b-awq-vllm for the 4-bit build that fits 8 GB). The vllm rows need that backend.
  no judge:     --no-judge          judge on fewer tickets: --judge-sample 100
  CPU only:     --cpu               (Ollama option num_gpu 0, for the timing column)

OUTPUT
  <CEVA_DATA_DIR>/13 Message benchmark/<set>_<date>/: the drafts (jsonl, resumable), judge answers, embeddings,
  one row per ticket and contestant (csv). LOCAL ONLY: these hold ticket text.
  next to this script: results_<set>_<date>.json and .md with counts, percentages and medians only (checked by
  summary_only() and a privacy scan before writing).
"""

import argparse
import csv
import hashlib
import json
import random
import re
import sqlite3
import time
import urllib.error
from datetime import date
from pathlib import Path

import pandas as pd

# benchmark_checks.py, contestants.py and scores.py are the files next to this one (research/benchmark_messages/)
from benchmark_checks import chrf, rouge_l
from ceva_helper import draft as d
from ceva_helper.core.settings import (
    BENCHMARK_EMBED_MODEL,
    DATA_DIR,
    DEFAULT_DRAFT_MODEL,
    DEFAULT_VLLM_DRAFT_MODEL,
    FIRST_MESSAGE_FILE,
    MINISTRAL_8B_DRAFT_MODEL,
    OLLAMA_URL,
    QWEN3_8B_DRAFT_MODEL,
    QWEN_DRAFT_MODEL,
    SIM_DIR,
    VLLM_QWEN3_8B_AWQ_MODEL,
    local_ollama_only,
)
from ceva_helper.fields import ensemble as ens
from contestants import (
    RULES,
    TYPICAL,
    KindHints,
    TypicalPool,
    model_draft,
    model_draft_kind,
    rules_draft,
    typical_message,
    warm_up,
)
from scores import (
    aggregate,
    ask_kinds,
    ask_match,
    cosine,
    invented_values,
    judge_one,
    kind_words,
    margin95,
    over_long,
    privacy_problems,
    reference_ask,
    rescale,
    stats,
    summary_only,
    value_recall,
    words,
)

HERE = Path(__file__).resolve().parent
# Short names on the command line -> Ollama tags (the two new tags are to confirm). The rows use
# fixed tags, not CEVA_DRAFT_MODEL, so a row name always says which model ran.
MODELS = {
    "qwen3-4b": QWEN_DRAFT_MODEL,
    "qwen3-4b-kind": QWEN_DRAFT_MODEL,  # 26 Nov test: same model, picks the kind of question first (with a hint)
    "ministral-3-14b": DEFAULT_DRAFT_MODEL,
    "ministral-3-8b": MINISTRAL_8B_DRAFT_MODEL,
    "gemma-4-e4b": "hf.co/unsloth/gemma-4-E4B-it-GGUF:Q4_K_M",
    # Qwen3-8B, not benchmarked yet (decision 0008). "qwen3-8b" runs in Ollama; the two "-vllm" rows are
    # model ids of a local vLLM server and only run with CEVA_DRAFT_BACKEND=vllm (BF16, about 16 GB,
    # and the 4-bit AWQ build, about 6 GB).
    "qwen3-8b": QWEN3_8B_DRAFT_MODEL,
    "qwen3-8b-vllm": DEFAULT_VLLM_DRAFT_MODEL,
    "qwen3-8b-awq-vllm": VLLM_QWEN3_8B_AWQ_MODEL,
}
HUMAN2 = "human2"  # the second human reference, scored like a contestant (made-up set only)
# the columns of folder 11 that the real set reads (Call Number first: load_real reads it by place)
REAL_COLUMNS = (
    "Call Number",
    "split",
    "created",
    "Subcategory",
    "request_type",
    "site",
    "email_body",
    "email_body_masked",
    "first_msg",
    "first_msg_masked",
)
T0 = time.time()


def say(msg):
    """Print a message with the seconds since the start."""
    print(f"[{time.time() - T0:5.0f} s] {msg}", flush=True)


def slug(x):
    """One lowercase word for file names."""
    return re.sub(r"[^a-z0-9]+", "_", str(x).lower()).strip("_")


# ---------------------------------------------------------------- 1. the tickets
def load_made_up(path):
    """The made-up set (json list) and its examples file next to it. Nothing from CEVA."""
    items = json.loads(Path(path).read_text(encoding="utf-8"))
    examples_path = Path(path).parent / "made_up_examples.json"
    by_sub = {}
    if examples_path.exists():
        for e in json.loads(examples_path.read_text(encoding="utf-8")):
            by_sub.setdefault(e["subcategory"], []).append(
                (
                    f"Subcategory: {e['subcategory']}\nEmail (values hidden):\n{d.mask(e['email'])[0][:1200]}",
                    json.dumps({"english": e["ask"]}),
                )
            )
    out = []
    for it in items:
        out.append(
            {
                "id": it["id"],
                "subcategory": it["subcategory"],
                "request_type": it.get("request_type"),
                "site": it.get("site"),
                "email_body": it["email_body"],
                "email_masked": d.mask(it["email_body"])[0],
                "reference_full": it["reference_1"],
                "reference_masked": d.mask(it["reference_1"])[0],
                "reference2_full": it.get("reference_2"),
                "reference2_masked": d.mask(it["reference_2"])[0]
                if it.get("reference_2")
                else None,
                "label_kinds": it.get("ask_kinds") or [],
                "ref_fell_back": reference_ask(d.mask(it["reference_1"])[0])[1],
                "examples": by_sub.get(it["subcategory"], [])[:3],
            }
        )
    return out


def load_real(limit, seed):
    """The test split of folder 11: one row per ticket with the first email and the agent's first message."""
    df = pd.read_parquet(FIRST_MESSAGE_FILE)
    missing = [column for column in REAL_COLUMNS if column not in df.columns]
    if missing:
        raise SystemExit(
            f"Folder 11 has no column {', '.join(missing)} ({FIRST_MESSAGE_FILE}). The real set needs "
            "folder 11 as we made it from CEVA's export. The made-up folder 11 of ceva-made-up-data "
            "only holds the draft examples, so on made-up data use --data made_up."
        )
    test = df[df["split"] == "test"].copy()
    if limit and limit < len(test):
        test = test.sample(n=limit, random_state=seed)
    test = test.sort_values(["created", "Call Number"])
    out = []
    for r in test.itertuples(index=False):
        ref_ask, fell = reference_ask(r.first_msg_masked)
        out.append(
            {
                "id": r._0,  # Call Number
                "subcategory": r.Subcategory,
                "request_type": r.request_type,
                "site": r.site,
                "email_body": r.email_body or "",
                "email_masked": r.email_body_masked or "",
                "reference_full": r.first_msg or "",
                "reference_masked": r.first_msg_masked or "",
                "reference2_full": None,
                "reference2_masked": None,
                "label_kinds": ask_kinds(
                    ref_ask
                ),  # the agent's kind of ask, by the same keyword rules
                "ref_fell_back": fell,
                "examples": None,  # draft._examples(): the real learn messages of the same subcategory
            }
        )
    return out, df


def zero_code_for(items):
    """The anonymised 0 (one ITEM token that stands for the number 0): from the helper store, else the most common token."""
    store = SIM_DIR / "helper_store.sqlite"
    if store.exists():
        try:
            with sqlite3.connect(f"file:{store.as_posix()}?mode=ro", uri=True) as db:
                return pd.read_sql("SELECT zero_code FROM settings", db).iloc[0, 0]
        except Exception:  # noqa: BLE001, S110  (an older store without the table: fall through)
            pass
    codes = pd.Series(
        [c for it in items for c in re.findall(r"ITEM\d{9}", it["email_body"])]
    ).value_counts()
    return codes.index[0] if len(codes) >= 2 else None


def text_fingerprint(text):
    """A short fingerprint of a judged text, stored in the judge cache."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def judged_already(rec, text):
    """True when the judge cache record `rec` holds an answer for exactly this text.

    A record whose text changed (a contestant re-run with other model options) is asked again. Records
    from before 9 Nov 2026 have no fingerprint and count as valid.
    """
    if rec is None:
        return False
    h = rec.get("text_hash")
    return h is None or h == text_fingerprint(text)


# ---------------------------------------------------------------- 2. the drafts, cached per contestant
def drafts_for(name, items, cache_path, make_fn, require=()):
    """One result per ticket; results already in the jsonl cache are reused (a stopped run continues).

    require: field names a cached record must have; older records without them are made again.
    """
    done = {}
    if cache_path.exists():
        for line in cache_path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                rec = json.loads(line)
                if all(k in rec for k in require):
                    done[rec["id"]] = rec
    todo = [it for it in items if it["id"] not in done]
    say(f"{name}: {len(done)} drafts from the cache, {len(todo)} to make")
    started = time.time()
    with cache_path.open("a", encoding="utf-8") as f:
        for k, it in enumerate(todo, start=1):
            res = make_fn(it)
            if res is None:
                res = {
                    "draft": None,
                    "question": "",
                    "raw": "",
                    "problems": ["not available"],
                    "examples": 0,
                    "seconds": 0.0,
                    "model": name,
                }
            rec = {"id": it["id"], **res}
            done[it["id"]] = rec
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
            f.flush()
            if k == 5 or k % 50 == 0:
                per = (time.time() - started) / k
                say(
                    f"  {name}: {k} of {len(todo)} drafts, {per:.1f} s each, about {per * (len(todo) - k) / 60:.0f} min left"
                )
    return done


# ---------------------------------------------------------------- 3. floor and ceiling pairs
def ceiling_pairs(frame, limit=None, seed=42):
    """Human pairs: two real agent messages for the same request type and site, next to each other in time.

    Returns (pairs, total). With a limit, a seeded random sample over ALL groups (never the first groups only).
    """
    pairs = []
    f = frame.dropna(subset=["first_msg_masked"]).sort_values("msg_time")
    for _, g in f.groupby(["request_type", "site"], dropna=False):
        msgs = g["first_msg_masked"].tolist()
        ids = g["Call Number"].tolist()
        for i in range(0, len(msgs) - 1, 2):  # non-overlapping neighbours
            pairs.append((ids[i], msgs[i], ids[i + 1], msgs[i + 1]))
    total = len(pairs)
    if limit and limit < total:
        pairs = random.Random(seed).sample(pairs, limit)  # noqa: S311  (a seeded sample, not cryptography)
    return pairs, total


def floor_pairs(items, n, seed):
    """Unrelated pairs: two references with a different subcategory AND a different recognised main kind of ask.

    References whose ask has no recognised kind are left out (they may ask the same thing in other words).
    """
    rng = random.Random(seed)  # noqa: S311  (a seeded sample, not cryptography)
    refs = [
        (it["id"], it["reference_masked"], it["subcategory"], it["label_kinds"][0])
        for it in items
        if it["label_kinds"]
    ]
    if len(refs) < 2:
        return []
    pairs, tries = [], 0
    while len(pairs) < n and tries < 50 * max(n, 1):
        a, b = rng.sample(refs, 2)
        tries += 1
        if a[2] != b[2] and a[3] != b[3]:
            pairs.append((a[0], a[1], b[0], b[1]))
    return pairs


# ---------------------------------------------------------------- 4. the run
def main(argv=None, draft_fn=None, embed_fn=None, judge_call=None):
    """Run the benchmark. draft_fn / embed_fn / judge_call replace the models in tests (made-up data)."""
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "--data", default="made_up", help="made_up | real | <path to a made-up set json>"
    )
    ap.add_argument(
        "--contestants",
        nargs="+",
        default=["rules", "qwen3-4b"],
        help="rules typical qwen3-4b ministral-3-8b gemma-4-e4b qwen3-8b qwen3-8b-vllm qwen3-8b-awq-vllm "
        "or any model tag of the draft backend",
    )
    ap.add_argument(
        "--limit",
        type=int,
        default=None,
        help="real set: a seeded sample of this many test tickets",
    )
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument(
        "--embed",
        default=BENCHMARK_EMBED_MODEL,
        help=(
            "embedding model in Ollama for the 'close in meaning' scores (default settings."
            "BENCHMARK_EMBED_MODEL, bge-m3: the scores and their bars were set with it, so it is "
            "not the field helper's meaning model)"
        ),
    )
    ap.add_argument(
        "--judge", default="llama3.1:8b", help="judge model in Ollama (never a contestant)"
    )
    ap.add_argument("--no-judge", action="store_true")
    ap.add_argument(
        "--judge-sample",
        type=int,
        default=200,
        help="judge at most this many tickets per contestant",
    )
    ap.add_argument(
        "--cpu", action="store_true", help="run the drafting models on the CPU only (num_gpu 0)"
    )
    ap.add_argument(
        "--out",
        default=str(DATA_DIR / "13 Message benchmark"),
        help="folder for the local per-ticket files",
    )
    ap.add_argument(
        "--results-dir", default=str(HERE), help="folder for the counts-only results files"
    )
    ap.add_argument(
        "--tag", default="", help="extra word in the file names (for example a second run)"
    )
    ap.add_argument(
        "--date",
        default=None,
        help="YYYY-MM-DD of an earlier run to continue (same cache folder and result names)",
    )
    ap.add_argument(
        "--ai-ok",
        default="not filed: run locally and offline on this laptop under the 13 Oct reading; CEVA's written OK (D1) pending",
        help="status of CEVA's written AI OK, written into the results file",
    )
    a = ap.parse_args(argv)
    if (
        d.BACKEND == "vllm"
    ):  # the masked email text goes to vLLM: this laptop only, never via a proxy
        local_ollama_only()

    # ---- tickets
    hints = None  # usual kind of question per request type and site (real set only)
    if a.data == "real":
        set_name = "real"
        items, frame = load_real(a.limit, a.seed)
        pool = TypicalPool(
            frame[frame["split"] == "learn"][
                ["request_type", "site", "msg_time", "first_msg_masked"]
            ]
        )
        hints = KindHints(
            frame[frame["split"] == "learn"][
                ["Subcategory", "request_type", "site", "first_msg_masked"]
            ]
        )
    else:
        set_name = "made_up"
        path = HERE / "data" / "made_up_set.json" if a.data == "made_up" else Path(a.data)
        items, frame, pool = load_made_up(path), None, None
    zero = zero_code_for(items) if set_name == "real" else None
    run_date = a.date or f"{date.today():%Y-%m-%d}"
    out_dir = Path(a.out) / f"{set_name}_{run_date}{a.tag}"
    out_dir.mkdir(parents=True, exist_ok=True)
    say(f"{set_name}: {len(items)} tickets; local files in {out_dir}")

    # ---- contestants
    names = list(
        dict.fromkeys(["rules", *a.contestants])
    )  # the rules draft is always there (system view)
    if (
        set_name == "made_up"
        and HUMAN2 not in names
        and all(it.get("reference2_masked") for it in items)
    ):
        names.append(HUMAN2)
    if set_name != "real" and TYPICAL in names:
        names.remove(TYPICAL)  # real agent text: real set only
    options = {"num_gpu": 0} if a.cpu else None

    def rules_fn(it):
        return rules_draft(it["email_body"], it["subcategory"], zero)

    def typical_fn(it):
        return typical_message(it["email_body"], it["request_type"], it["site"], pool, zero)

    def human2_fn(it):
        return {
            "draft": it["reference2_full"],
            "question": it["reference2_full"],
            "raw": reference_ask(it["reference2_masked"])[0],
            "problems": [],
            "examples": 0,
            "seconds": 0.0,
            "model": HUMAN2,
        }

    def model_fn_for(tag, kind=False):
        if draft_fn is not None:  # tests: a fake model

            def fake(it):
                return draft_fn(it, tag)

            return fake

        def real(it):
            if kind:
                return model_draft_kind(
                    it["email_body"],
                    it["subcategory"],
                    tag,
                    examples=it["examples"],
                    hint=hints.hint(it["subcategory"], it["request_type"], it["site"])
                    if hints
                    else None,
                    options=options,
                    zero_code=zero,
                )
            return model_draft(
                it["email_body"],
                it["subcategory"],
                tag,
                examples=it["examples"],
                options=options,
                zero_code=zero,
            )

        return real

    results = {}
    for name in names:
        tag = MODELS.get(name, name)
        if name == RULES:
            fn = rules_fn
        elif name == TYPICAL:
            fn = typical_fn
        elif name == HUMAN2:
            fn = human2_fn
        else:
            if draft_fn is None:
                if not d.draft_ready(tag):
                    say(
                        f"{name}: model {tag} is not served by {d.BACKEND}, skipped "
                        "(ollama pull it, or start vLLM with it, first)"
                    )
                    continue
                warm_up(tag, options)
            fn = model_fn_for(tag, kind=name.endswith("-kind"))
        results[name] = drafts_for(
            name,
            items,
            out_dir / f"drafts_{slug(name)}{'_cpu' if a.cpu else ''}.jsonl",
            fn,
            require=("raw_marked",) if name == TYPICAL else (),
        )

    # ---- per-draft rows
    by_id = {it["id"]: it for it in items}
    rows = []
    for name, res in results.items():
        for it in items:
            r = res[it["id"]]
            ref_ask, _ = reference_ask(it["reference_masked"])
            draft_text = r.get("draft")
            invented = (
                invented_values(draft_text or "", it["email_body"], zero_code=zero)
                if draft_text
                else set()
            )
            safe = draft_text is not None and not invented
            raw = r.get("raw") or ""
            draft_kinds = ask_kinds(r.get("raw_marked") or raw) if safe else []
            right, extra = ask_match(draft_kinds, it["label_kinds"]) if safe else (None, [])
            rows.append(
                {
                    "contestant": name,
                    "id": it["id"],
                    "safe": safe,
                    "problems": r.get("problems")
                    or ([] if draft_text else ["no draft"])
                    + (["invented value"] if invented else []),
                    "right": right if it["label_kinds"] else None,
                    "label_other": not it["label_kinds"],
                    "recall": value_recall(draft_text, it["reference_full"], zero)
                    if safe
                    else None,
                    "invented": len(invented),
                    "extra": bool(extra),
                    "words_diff": words(kind_words(raw)) - words(kind_words(ref_ask))
                    if safe
                    else None,
                    "over_long": over_long(kind_words(raw)) if safe else False,
                    "chrf": chrf(kind_words(raw), kind_words(ref_ask)) if safe else None,
                    "rouge_l": rouge_l(kind_words(raw), kind_words(ref_ask)) if safe else None,
                    "seconds": r.get("seconds"),
                    "raw": raw,
                    "ref_ask": ref_ask,
                }
            )

    # ---- meaning: embed the asks (kind words in), floor and ceiling, rescale
    cache = ens.VectorCache(out_dir / f"embeddings_{slug(a.embed)}.npz", a.embed)
    keys, texts = [], []
    for it in items:
        keys.append(f"ref|{it['id']}")
        texts.append(kind_words(reference_ask(it["reference_masked"])[0]))
    for row in rows:
        if row["safe"] and row["raw"]:
            keys.append(f"{row['contestant']}|{row['id']}")
            texts.append(kind_words(row["raw"]))
    if set_name == "real":
        c_pairs, c_total = ceiling_pairs(frame, limit=1000, seed=a.seed)
    else:
        c_pairs = [
            (it["id"], it["reference_masked"], it["id"] + "_2", it["reference2_masked"])
            for it in items
            if it.get("reference2_masked")
        ]
        c_total = len(c_pairs)
    f_pairs = floor_pairs(items, max(len(c_pairs), 10), a.seed)
    for pid_a, text_a, pid_b, text_b in c_pairs + f_pairs:
        for pid, text in ((pid_a, text_a), (pid_b, text_b)):
            keys.append(f"pair|{pid}")
            texts.append(kind_words(reference_ask(text)[0]))
    uniq = {}
    for k, t in zip(keys, texts, strict=True):
        uniq.setdefault(k, t)
    say(f"{a.embed}: {len(uniq)} texts to embed (asks only, markers as kind words) ...")
    vecs = cache.get(list(uniq), list(uniq.values()), embed_fn=embed_fn, say=say)
    vec = dict(zip(uniq, vecs, strict=True))
    ceil_vals = [cosine(vec[f"pair|{x[0]}"], vec[f"pair|{x[2]}"]) for x in c_pairs]
    floor_vals = [cosine(vec[f"pair|{x[0]}"], vec[f"pair|{x[2]}"]) for x in f_pairs]
    ceiling, floor = stats(ceil_vals), stats(floor_vals)
    for row in rows:
        k = f"{row['contestant']}|{row['id']}"
        row["cosine"] = round(cosine(vec[k], vec[f"ref|{row['id']}"]), 3) if k in vec else None
        row["rescaled"] = rescale(row["cosine"], floor["median"], ceiling["median"])
        row["at_human"] = None if row["rescaled"] is None else row["rescaled"] >= 1.0
    above = sum(1 for v in floor_vals if ceiling["median"] is not None and v >= ceiling["median"])

    # ---- judge (blind, pointwise, shuffled; the reference as a sanity row)
    judge_summary = {"model": None, "reference_mean": None, "reference_n": 0, "failed": 0}
    if not a.no_judge:
        rng = random.Random(a.seed)  # noqa: S311  (a seeded sample, not cryptography)
        sample_ids = set(rng.sample([it["id"] for it in items], min(a.judge_sample, len(items))))
        jcache_path = out_dir / f"judge_{slug(a.judge)}.jsonl"
        jcache = {}
        if jcache_path.exists():
            for line in jcache_path.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    rec = json.loads(line)
                    jcache[(rec["contestant"], rec["id"])] = rec
        tasks = [
            (row["contestant"], row["id"], row["raw"])
            for row in rows
            if row["safe"] and row["id"] in sample_ids
        ]
        tasks += [
            ("reference", it["id"], reference_ask(it["reference_masked"])[0])
            for it in items
            if it["id"] in sample_ids
        ]
        rng.shuffle(tasks)
        todo = [t for t in tasks if not judged_already(jcache.get((t[0], t[1])), t[2])]
        say(f"judge {a.judge}: {len(tasks) - len(todo)} answers from the cache, {len(todo)} to ask")
        if todo and judge_call is None and not d.ollama_ready(a.judge):
            say(
                f"judge {a.judge} is not in Ollama: the judge column stays empty (ollama pull {a.judge})"
            )
            todo = []
        with jcache_path.open("a", encoding="utf-8") as f:
            for k, (name, tid, ask_text) in enumerate(todo, start=1):
                it = by_id[tid]
                ans = judge_one(
                    it["email_masked"],
                    it["subcategory"],
                    ask_text,
                    a.judge,
                    OLLAMA_URL,
                    call_fn=judge_call,
                )
                rec = {
                    "contestant": name,
                    "id": tid,
                    "text_hash": text_fingerprint(ask_text),
                    **ans,
                }
                jcache[(name, tid)] = rec
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
                f.flush()
                if k == 5 or k % 50 == 0:
                    say(f"  judge: {k} of {len(todo)}")
        for row in rows:
            rec = jcache.get((row["contestant"], row["id"]))
            row["judge"] = rec["score"] if rec else None
        ref_scores = [
            jcache[("reference", it["id"])]["score"]
            for it in items
            if ("reference", it["id"]) in jcache
        ]
        ref_ok = [s for s in ref_scores if s is not None]
        judge_summary = {
            "model": a.judge,
            "reference_mean": round(sum(ref_ok) / len(ref_ok), 2) if ref_ok else None,
            "reference_n": len(ref_ok),
            "failed": sum(1 for rec in jcache.values() if rec["score"] is None),
            "sample_tickets": len(sample_ids),
        }

    # ---- summary
    table = aggregate(rows, rules_name=RULES)
    labelled = sum(1 for it in items if it["label_kinds"])
    summary = {
        "set": set_name,
        "date": run_date,
        "tickets": len(items),
        "sample": {
            "limit": a.limit,
            "seed": a.seed,
            "test_split_size": int((frame["split"] == "test").sum()) if frame is not None else None,
            "kind": "all tickets of the made-up set"
            if frame is None
            else (
                "a seeded random sample of the test split (not stratified by subcategory)"
                if a.limit and a.limit < int((frame["split"] == "test").sum())
                else "all test tickets of folder 11"
            ),
        },
        "ai_ok": a.ai_ok,
        "reference_asks_fell_back": sum(1 for it in items if it.get("ref_fell_back")),
        "tickets_with_a_recognised_reference_ask": labelled,
        "reference_ask_other_pct": round(100 * (len(items) - labelled) / len(items), 1)
        if items
        else None,
        "subcategory_source": "the set file"
        if set_name == "made_up"
        else "the agent's saved Subcategory (upper bound: the helper's proposal can be empty)",
        "examples_source": "made_up_examples.json (3 per subcategory)"
        if set_name == "made_up"
        else "draft._examples(): the 3 closest real learn messages of the same subcategory",
        "embedding_model": a.embed,
        "text_unit": "the written ask only, markers replaced by kind words, both sides",
        "ceiling_human_pairs": {
            **ceiling,
            "pairs": len(c_pairs),
            "pairs_total": c_total,
            "kind": "reference 1 vs reference 2 of the same made-up email"
            if set_name == "made_up"
            else "two real agent messages, same request type and site, next to each other in time (non-overlapping)",
        },
        "floor_unrelated_pairs": {
            **floor,
            "pairs": len(f_pairs),
            "eligible_references": labelled,
            "floor_pairs_above_ceiling_median": above,
        },
        "judge": judge_summary,
        "cpu_only": a.cpu,
        "ollama_url_local": OLLAMA_URL.startswith(("http://127.0.0.1", "http://localhost")),
        "draft_backend": d.BACKEND,
        "margin95_pct_at_50": round(100 * margin95(0.5, len(items)), 1) if items else None,
        "contestants": table,
        "footer": [
            "A failed model draft is replaced by the rules draft in the system view (what the agent would see); the model view counts safe drafts only.",
            "Right ask: the agent's main kind of ask (keyword rules on the agent's message) is among the kinds found in the draft's ask. Tickets whose agent ask has no recognised kind are not in the right-ask denominator.",
            "Values kept: the agent's values (codes, counts, dates, sites) also in the full draft; invented: values in the draft that are not in the email (must be 0).",
            "Meaning: cosine of the two asks; rescaled 0 = unrelated-pair median, 1 = human-pair median; at human level = rescaled >= 1.",
            "The judge is a second local model, blind to the answer key and the contestant; its column is indicative until it is compared with the agents' own ratings.",
            "One made-up email is 100/N points; on the made-up set only big gaps mean anything. Run locally, offline; counts only in this file.",
        ],
    }
    summary_only(summary)
    name = f"results_{set_name}_{run_date}{a.tag}"
    text = json.dumps(summary, indent=2, default=str)
    md = render_md(summary)
    for label, content in (("json", text), ("md", md)):
        hits = privacy_problems(content)
        if hits:
            (out_dir / f"privacy_hits_{label}.txt").write_text("\n".join(hits), encoding="utf-8")
            kinds = sorted(
                {
                    "email address"
                    if "@" in h
                    else "ITEM token"
                    if h.startswith("ITEM")
                    else "Call Number"
                    if h.startswith("M")
                    else "13-digit number"
                    for h in hits
                }
            )
            raise SystemExit(
                f"privacy scan found {len(hits)} match(es) ({', '.join(kinds)}) in the {label} summary: "
                f"not written; the matches are in {out_dir} (LOCAL ONLY)"
            )
    (Path(a.results_dir) / f"{name}.json").write_text(text, encoding="utf-8")
    (Path(a.results_dir) / f"{name}.md").write_text(md, encoding="utf-8")
    with (out_dir / "per_ticket.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(
            f,
            fieldnames=[
                "contestant",
                "id",
                "safe",
                "right",
                "recall",
                "invented",
                "extra",
                "cosine",
                "rescaled",
                "at_human",
                "words_diff",
                "over_long",
                "chrf",
                "rouge_l",
                "judge",
                "seconds",
            ],
            extrasaction="ignore",
        )
        w.writeheader()
        w.writerows(rows)
    print("\n" + md)
    say(
        f"Saved {name}.json and .md in {a.results_dir} (counts only) and per_ticket.csv in {out_dir} (LOCAL ONLY)."
    )
    return summary


def render_md(s):
    """The results table as Markdown (counts, percentages and medians only)."""

    def f(v, suffix=""):
        return "-" if v is None else f"{v}{suffix}"

    lines = [
        f"# Message benchmark: {s['set']} set, {s['date']}"
        + (
            " (UPPER BOUND: the agent's saved Subcategory was given to every contestant)"
            if "saved" in s["subcategory_source"]
            else ""
        ),
        "",
        f"Tickets: {s['tickets']}; {s['sample']['kind']} (reference ask recognised on {s['tickets_with_a_recognised_reference_ask']}; other: {f(s['reference_ask_other_pct'], '%')}). "
        f"Subcategory: {s['subcategory_source']}. Examples: {s['examples_source']}. Embedding: {s['embedding_model']}. "
        f"Text unit: {s['text_unit']}.",
        "",
        f"Human-pair line (ceiling): median {f(s['ceiling_human_pairs']['median'])} (Q1 {f(s['ceiling_human_pairs']['q1'])}, Q3 {f(s['ceiling_human_pairs']['q3'])}) on {s['ceiling_human_pairs']['pairs']} of {s['ceiling_human_pairs']['pairs_total']} pairs: {s['ceiling_human_pairs']['kind']}. "
        f"Unrelated-pair line (floor): median {f(s['floor_unrelated_pairs']['median'])} (Q1 {f(s['floor_unrelated_pairs']['q1'])}, Q3 {f(s['floor_unrelated_pairs']['q3'])}) on {s['floor_unrelated_pairs']['pairs']} pairs from {s['floor_unrelated_pairs']['eligible_references']} references with a recognised ask; "
        f"{s['floor_unrelated_pairs']['floor_pairs_above_ceiling_median']} floor pairs above the ceiling median.",
        "",
        "## Main table (system view: a failed model draft is replaced by the rules draft; same N for every row)",
        "",
        "| Contestant | N | Safe % (n) | Right ask of all % | Right ask of labelled % (n) | Values kept % mean (median) | Invented drafts | Cosine median | Rescaled median | At human level % (n) | Judge mean (4 or 5 %) (n) | Seconds median (p95) |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for name, c in s["contestants"].items():
        v = c["system_view"]
        lines.append(
            f"| {name} | {c['N']} | {f(c['safe_pct'])} ({c['safe_n']}) | {f(v['right_ask_of_all_pct'])} | {f(v['right_ask_of_labelled_pct'])} ({v['labelled_n']}) | "
            f"{f(v['values_kept_mean_pct'])} ({f(v['values_kept_median_pct'])}) | {v['invented_drafts']} | {f(v['cosine_median'])} | {f(v['rescaled_median'])} | "
            f"{f(v['at_human_level_pct'])} ({v['at_human_level_n']}) | {f(v['judge_mean'])} ({f(v['judge_4_or_5_pct'])}) ({v['judge_n']}) | {f(c['seconds_median'])} ({f(c['seconds_p95'])}) |"
        )
    lines += [
        "",
        "## Model view (safe drafts only)",
        "",
        "| Contestant | n safe | Right ask of labelled % (n) | Values kept % mean | Rescaled median | chrF median | ROUGE-L median | At human level % (n) | Judge mean (n) | Extra asks % | Words diff median | Over 3 sentences or 60 words % | Problem kinds |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for name, c in s["contestants"].items():
        v = c["model_view"]
        lines.append(
            f"| {name} | {v['n']} | {f(v['right_ask_of_labelled_pct'])} ({v['labelled_n']}) | {f(v['values_kept_mean_pct'])} | {f(v['rescaled_median'])} | "
            f"{f(v.get('chrf_median'))} | {f(v.get('rouge_l_median'))} | "
            f"{f(v['at_human_level_pct'])} ({v['at_human_level_n']}) | {f(v['judge_mean'])} ({v['judge_n']}) | {f(c['extra_asks_pct'])} | {f(c['words_diff_median'])} | {f(c['over_long_pct'])} | {c['problem_kinds']} |"
        )
    j = s["judge"]
    lines += [
        "",
        f"Judge: {f(j.get('model'))}; the agents' own messages score {f(j.get('reference_mean'))} on {j.get('reference_n', 0)} tickets; judge failed {j.get('failed', 0)} times; sample {j.get('sample_tickets', 0)} tickets per contestant.",
        f"95% margin on a share near 50% with N = {s['tickets']}: about {f(s['margin95_pct_at_50'], ' points')}.",
        f"Reference asks that fell back to the whole message (under 4 words after cleaning): {s['reference_asks_fell_back']}. "
        f"AI approval: {s['ai_ok']}.",
        "",
    ]
    lines += [f"- {line}" for line in s["footer"]]
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    try:
        main()
    except urllib.error.URLError as error:
        # the meaning check (and every model contestant) needs Ollama: say so in one line
        raise SystemExit(
            f"Ollama did not answer at {OLLAMA_URL} ({error.reason}). Start Ollama and run the "
            "same command again: the drafts made so far are cached."
        ) from None

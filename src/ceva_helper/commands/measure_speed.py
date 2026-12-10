"""Measure how fast the helper is on this laptop, per step, on MADE-UP emails only.

Run it in the code folder (the one with pyproject.toml), in a plain PowerShell window:

    uv run ceva-measure-speed
    uv run ceva-measure-speed --shape export --with-models --draft 20
    uv run ceva-measure-speed --shape export --with-models --draft 20 --cpu

What it times, per ticket (median and the slowest 5 percent):
  A. the fixed rules: clean the email, read the form, propose the five fields, checks
  B. the two field models (only with --with-models): the meaning model's call to Ollama
     (the embedding model) and the rest (words model, averaging, decision)
  C. the draft message (only with --draft N: N drafts after one extra first draft): one call to the local
     draft model in Ollama plus the safety check. Like the app, it adds up to 3 agent examples from
     folder 11 when that folder is there (--no-examples leaves them out)
With --cpu, Ollama is asked to use no graphics card (num_gpu 0), to see the speed on a laptop
without one. The first call of each model also loads it; that time is shown on its own.

The emails are invented by the made-up fake TOPdesk (topdesk/fake_server.py); no CEVA ticket
is read. The trained field model file, if used, is only loaded. Nothing is written to disk;
the only network calls go to Ollama on this laptop (127.0.0.1).
"""

import argparse
import ctypes
import json
import os
import platform
import statistics
import sys
import time
import urllib.parse
import urllib.request

import numpy as np

from ceva_helper.core import pipeline
from ceva_helper.core.settings import (
    DRAFT_BACKEND,
    OLLAMA_URL,
    SIM_DIR,
    VLLM_SERVERS,
    VLLM_TRUSTED_HOSTS,
    VLLM_URL,
)
from ceva_helper.topdesk import readonly_test as td
from ceva_helper.topdesk.fake_server import make_incidents


def ms(seconds):
    """Seconds as milliseconds: one decimal under 10 ms, else rounded."""
    value = seconds * 1000
    return f"{value:.1f} ms" if value < 10 else f"{value:,.0f} ms"


def stats(times):
    """(median, 95th percentile, count) of a list of seconds; None when empty."""
    if not times:
        return None
    ordered = sorted(times)
    p95 = ordered[min(len(ordered) - 1, int(round(0.95 * (len(ordered) - 1))))]
    return statistics.median(ordered), p95, len(ordered)


def ram_total_gb():
    """Total memory of this laptop in GB (Windows), or None."""
    if os.name != "nt":
        return None

    class Status(ctypes.Structure):
        _fields_ = [  # noqa: RUF012  (the layout Windows expects)
            ("dwLength", ctypes.c_ulong),
            ("dwMemoryLoad", ctypes.c_ulong),
            ("ullTotalPhys", ctypes.c_ulonglong),
            ("ullAvailPhys", ctypes.c_ulonglong),
            ("ullTotalPageFile", ctypes.c_ulonglong),
            ("ullAvailPageFile", ctypes.c_ulonglong),
            ("ullTotalVirtual", ctypes.c_ulonglong),
            ("ullAvailVirtual", ctypes.c_ulonglong),
            ("sullAvailExtendedVirtual", ctypes.c_ulonglong),
        ]

    status = Status()
    status.dwLength = ctypes.sizeof(Status)
    if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
        return status.ullTotalPhys / 1e9
    return None


def peak_python_mb():
    """The most memory this Python program used so far, in MB (Windows), or None."""
    if os.name != "nt":
        return None

    class Counters(ctypes.Structure):
        _fields_ = [  # noqa: RUF012  (the layout Windows expects)
            ("cb", ctypes.c_ulong),
            ("PageFaultCount", ctypes.c_ulong),
            ("PeakWorkingSetSize", ctypes.c_size_t),
            ("WorkingSetSize", ctypes.c_size_t),
            ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
            ("QuotaPagedPoolUsage", ctypes.c_size_t),
            ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
            ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
            ("PagefileUsage", ctypes.c_size_t),
            ("PeakPagefileUsage", ctypes.c_size_t),
        ]

    counters = Counters()
    counters.cb = ctypes.sizeof(Counters)
    # the handle types must be set, or the 64-bit handle is cut to 32 bits and the call fails
    current = ctypes.windll.kernel32.GetCurrentProcess
    current.restype = ctypes.c_void_p
    info = ctypes.windll.psapi.GetProcessMemoryInfo
    info.argtypes = [ctypes.c_void_p, ctypes.POINTER(Counters), ctypes.c_ulong]
    if info(current(), ctypes.byref(counters), counters.cb):
        return counters.PeakWorkingSetSize / 1e6
    return None


def _ollama(path, body=None, timeout=600):
    """One call to Ollama on this laptop (never through a proxy). Returns the JSON answer."""
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(  # noqa: S310  (our own local Ollama)
        OLLAMA_URL.rstrip("/") + path, data=data, headers={"Content-Type": "application/json"}
    )
    with opener.open(req, timeout=timeout) as resp:
        return json.loads(resp.read())


def loaded_models():
    """What Ollama has in memory now: name, total size and how much sits on the graphics card."""
    try:
        return [
            (m["name"], m.get("size", 0) / 1e9, m.get("size_vram", 0) / 1e9)
            for m in _ollama("/api/ps", timeout=5).get("models", [])
        ]
    except (OSError, ValueError, KeyError):
        return []


def make_embed_fn(model, cpu):
    """The same request as ensemble.ollama_embed, with no graphics card when cpu is True."""
    options = {"num_ctx": 2048}
    if cpu:
        options["num_gpu"] = 0

    def embed(texts):
        answer = _ollama("/api/embed", {"model": model, "input": list(texts), "options": options})
        return np.asarray(answer["embeddings"], dtype=np.float32)

    return embed


def stay_local():
    """Stop when OLLAMA_URL (or VLLM_URL, when vLLM writes the drafts) is another computer, and make the calls skip the proxy."""
    checks = [("OLLAMA_URL", td.OLLAMA_URL, "http://127.0.0.1:11434")]
    if DRAFT_BACKEND == "vllm":
        checks += [
            ("CEVA_VLLM_SERVERS" if VLLM_SERVERS else "VLLM_URL", address, "http://127.0.0.1:8000")
            for address in [a for _m, a in VLLM_SERVERS] or [VLLM_URL]
        ]
    for name, url, example in checks:
        host = urllib.parse.urlsplit(url).hostname or ""
        trusted = VLLM_TRUSTED_HOSTS if name != "OLLAMA_URL" else ()
        if host not in td.LOCAL_HOSTS and host not in trusted:
            raise SystemExit(
                f"{name} is {url}, which is not this laptop. Set it to {example} (or remove it): "
                "the speed test only calls the local model servers on this laptop."
            )
    td.no_proxy_for_ollama()


def main(argv=None):
    """Time every step on made-up tickets and print one table."""
    ap = argparse.ArgumentParser(prog="ceva-measure-speed", description=__doc__.splitlines()[0])
    ap.add_argument("--tickets", type=int, default=100, help="made-up tickets to time (100)")
    ap.add_argument("--shape", default="live", choices=("export", "live"), help="email shape")
    ap.add_argument("--with-models", action="store_true", help="also time the two field models")
    ap.add_argument("--draft", type=int, default=0, metavar="N", help="time the draft on N tickets")
    ap.add_argument("--cpu", action="store_true", help="ask Ollama to use no graphics card")
    ap.add_argument(
        "--no-examples",
        action="store_true",
        help="draft without example messages (up to 3, from folder 11 of the data folder)",
    )
    a = ap.parse_args(argv)

    pipeline.TEXT_MODE = a.shape  # live text for live emails, export text for export emails
    print("SPEED OF THE HELPER ON THIS LAPTOP (made-up emails, nothing saved)")
    ram = ram_total_gb()
    print(
        f"Laptop: {platform.processor() or platform.machine()}, {os.cpu_count()} logical cores, "
        f"{f'{ram:.1f} GB memory' if ram else 'memory unknown'}. Python {platform.python_version()}."
    )
    print(
        f"Ollama asked to use: {'CPU only (no graphics card)' if a.cpu else 'graphics card if present'}."
    )

    lookups, zero_code, settings = td.load_store()
    incidents = make_incidents(a.shape, lookups, a.tickets)
    tickets = [td.to_ticket(inc)[0] for inc in incidents]
    tickets = [t for t in tickets if t["request"]]
    print(f"Made-up tickets: {len(tickets)} (shape {a.shape}).")

    # ---------------------------------------------------------------- A. rules
    for t in tickets[:3]:  # warm-up: first imports and compiled patterns
        pipeline.run(t, lookups, {}, zero_code)
    rules = []
    results = []
    for t in tickets:
        start = time.perf_counter()
        results.append(pipeline.run(t, lookups, {}, zero_code))
        rules.append(time.perf_counter() - start)

    # ---------------------------------------------------------------- B. field models
    embed_times, model_total, load_time, first_embed, describe = [], [], None, None, ""
    if a.with_models:
        stay_local()
        from ceva_helper.fields.field_model import FieldModel

        start = time.perf_counter()
        model, reason = FieldModel.load(SIM_DIR / "field_model.joblib", settings.get("test_start"))
        load_time = time.perf_counter() - start
        if model is None:
            load_time = None
            print(f"Field models: not available ({reason}). Step B is skipped.")
        else:
            describe = model.describe()
            if model.has_meaning:
                inner = make_embed_fn(model.b["embed"]["model"], a.cpu)

                def timed(texts):
                    s = time.perf_counter()
                    out = inner(texts)
                    embed_times.append(time.perf_counter() - s)
                    return out

                model.embed_fn = timed
                s = time.perf_counter()
                pipeline.run(
                    tickets[0], lookups, {}, zero_code, field_model=model
                )  # loads the embedding model
                first_embed = time.perf_counter() - s
                embed_times.clear()
            for t in tickets:
                start = time.perf_counter()
                pipeline.run(t, lookups, {}, zero_code, field_model=model)
                model_total.append(time.perf_counter() - start)
            if model.note:
                print(f"Note from the field models: {model.note}")

    # ---------------------------------------------------------------- C. draft
    draft_times, first_draft, safe, with_examples = [], None, 0, 0
    if a.draft > 0:
        stay_local()
        from ceva_helper import draft

        if not draft.draft_ready():
            print(
                "Draft: the model server (Ollama or vLLM) or the draft model is not running. Step C is skipped."
            )
        else:
            options = {"num_gpu": 0} if a.cpu else None
            todo = list(zip(tickets, results, strict=True))[: a.draft + 1]
            for i, (_t, r) in enumerate(todo):
                body = r["parts"]["body"]
                sub = (r["proposals"].get("Subcategory") or (None,))[0]
                start = time.perf_counter()
                # examples=None is what the app does: up to 3 agent examples from folder 11 when it is there
                examples = [] if a.no_examples else None
                out = draft.first_message(body, sub, zero_code, examples=examples, options=options)
                took = time.perf_counter() - start
                if i == 0:
                    first_draft = took  # includes loading the model
                    continue
                draft_times.append(took)
                safe += bool(out.get("draft"))
                with_examples += out.get("examples", 0) > 0

    # ---------------------------------------------------------------- the table
    print()
    print(f"  {'step':<52} {'median':>10} {'slowest 5%':>12} {'tickets':>8}")
    rows = [("A. fixed rules (clean, read form, five fields, checks)", stats(rules))]
    if model_total:
        rows.append(("B. rules + both field models, all together", stats(model_total)))
        if embed_times:
            rows.append(("   of which: meaning model call to Ollama", stats(embed_times)))
    if draft_times:
        rows.append(("C. draft message (one local model call + safety check)", stats(draft_times)))
    for name, st in rows:
        if st:
            print(f"  {name:<52} {ms(st[0]):>10} {ms(st[1]):>12} {st[2]:>8}")
    print()
    if load_time is not None:
        print(
            f"Loading the field model file: {ms(load_time)} (once, when the tool starts). {describe}"
        )
    if first_embed is not None:
        print(
            f"First ticket with the meaning model (includes loading the embedding model): {ms(first_embed)}"
        )
    if first_draft is not None:
        print(f"First draft (includes loading the draft model): {ms(first_draft)}")
    if draft_times:
        print(f"Safe drafts on these made-up tickets: {safe} of {len(draft_times)}")
        print(
            f"Drafts made with agent examples in the prompt: {with_examples} of {len(draft_times)}"
        )
    per_ticket = statistics.median(model_total or rules)
    if draft_times:
        per_ticket += statistics.median(draft_times)
    # the rules alone take well under a millisecond: then show milliseconds, not "0.00 s"
    shown = f"{per_ticket:.2f} s" if per_ticket >= 0.1 else f"{per_ticket * 1000:.2f} ms"
    print(f"Helper time per ticket (median, all steps used above): {shown}")
    print(
        f"That is about {3600 / per_ticket:,.0f} tickets per hour on this laptop, one after the other."
    )
    for name, size, vram in loaded_models():
        where = (
            "graphics card"
            if vram >= size * 0.9
            else ("partly graphics card" if vram > 0 else "CPU memory")
        )
        print(f"Ollama has {name} loaded: {size:.1f} GB, in {where} ({vram:.1f} GB on the card).")
    peak = peak_python_mb()
    if peak:
        print(f"Peak memory of this Python program: {peak:,.0f} MB (Ollama's models come on top).")
    if a.cpu and (a.with_models or a.draft > 0):
        # Ollama keeps a model where it was loaded until its keep-alive time is over
        print(
            "After --cpu the models stay loaded on the processor. Before a run without --cpu, "
            "unload them with 'ollama stop <model name>' (the names are in 'ollama ps')."
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())

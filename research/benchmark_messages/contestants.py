"""Contestants of the message benchmark: who writes the first message to the warehouse colleague.

  rules draft      no model: one fixed polite sentence per subcategory (the most common ask of that subcategory),
                   the email's own problem text quoted in Dutch, and the form lines copied by draft.form_block()
  typical message  no model: the most typical real agent ask for the same request type and site (real set only),
                   markers replaced by kind words, plus this email's form lines
  model draft      a local model in Ollama writes the ask through draft.first_message(); the rules add the form lines
Every contestant returns the same dict shape as draft.first_message(): draft, question, raw, problems, examples,
seconds, model.
"""

import contextlib
import json
import re
import time

from ceva_helper import draft as d
from ceva_helper.core.pipeline import read_form
from scores import kind_words, main_kind, reference_ask, values_of

# the most common kind of ask per subcategory, as one fixed sentence without digits (plan section 2)
FIXED_ASK = {
    "Hermetingsverzoek": "Could you please re-measure this item and check its dimensions and weight?",
    "Missende items": "Could you please search the stock location for the missing items?",
    "Omstickerverzoek": "Could you please relabel this item?",
    "Surplus": "Could you please check the inbound booking for this surplus?",
    "Correctie verzoek": "Could you please check the inbound booking for this request?",
    "Informatievoorziening": "Could you please give us more information about this request?",
    "Voorraadcontrole": "Could you please count the stock for this item?",
}
DEFAULT_ASK = "Could you please check the items below?"
RULES = "rules"
TYPICAL = "typical"
WORD = re.compile(r"[a-z]+")


def fixed_ask(subcategory):
    """The rules draft's sentence for a subcategory (the default sentence when the subcategory is unknown)."""
    return FIXED_ASK.get(subcategory or "", DEFAULT_ASK)


def problem_text(email_body, limit=600):
    """The email's own words: the problem description of the form plus any free-text lines.

    Cut at a space when it is long, and not at all when the cut would make a value the email does not hold.
    """
    form = read_form(email_body or "")
    problem = form.get("problem", {}).get("value", "").strip()
    free = []
    for line in (email_body or "").split("\n"):
        s = line.strip()
        if not s or d.FORM_LINE.match(s):
            continue
        if re.search(r"ITEM\d{9}|\d{13}", s) and re.fullmatch(r"[\sA-Z0-9_,;:.\-x]*", s):
            continue  # a product line
        free.append(s)
    text = " ".join(free)
    if problem and problem not in text:
        text = (problem + " " + text).strip()
    if len(text) <= limit:
        return text
    cut = text[:limit].rsplit(None, 1)[0]  # end at a space, never inside a word, code or number
    if values_of(cut, with_numbers=True) - values_of(text, with_numbers=True):
        return text  # a cut would create a value the email does not hold: keep it all
    return cut


def _wrap(question, email_body, zero_code=None):
    block = d.form_block(email_body, zero_code)
    return "Hi,\n\n" + question + ("\n\n" + block if block else "") + "\n\nThanks"


def rules_draft(email_body, subcategory, zero_code=None):
    """The no-model draft: fixed sentence + quoted problem text + form lines. Always safe by construction."""
    start = time.perf_counter()
    ask = fixed_ask(subcategory)
    problem = problem_text(email_body)
    question = ask + (f"\n\nFrom the email: {problem}" if problem else "")
    return {
        "draft": _wrap(question, email_body, zero_code),
        "question": question,
        "raw": ask,  # the ask only, for the meaning score and the judge
        "problems": [],
        "examples": 0,
        "seconds": round(time.perf_counter() - start, 3),
        "model": RULES,
    }


class TypicalPool:
    """The most typical real agent ask per (request type, site), from the learn messages (real set only).

    pool: DataFrame with request_type, site, msg_time, first_msg_masked. For a group, the latest `latest`
    messages are taken and the one with the highest average word overlap with the others is the typical one.
    typical_ask() returns it WITH its markers; typical_message() shows it with kind words.
    """

    def __init__(self, pool, latest=150):
        """Keep the pool and prepare an empty cache per group."""
        self.pool = pool
        self.latest = latest
        self._cache = {}

    def _pick(self, group):
        g = group.sort_values("msg_time").tail(self.latest)
        asks = [reference_ask(m)[0] for m in g["first_msg_masked"]]
        sets = [set(WORD.findall(kind_words(a).lower())) for a in asks]
        best, best_score = None, -1.0
        for i, s in enumerate(sets):
            if not s:
                continue
            others = [t for j, t in enumerate(sets) if j != i and t]
            score = sum(len(s & t) / len(s | t) for t in others) / len(others) if others else 0.0
            if score > best_score:
                best, best_score = asks[i], score
        return best

    def typical_ask(self, request_type, site):
        """The typical ask for this request type and site (else the request type alone), markers kept."""
        key = (request_type, site)
        if key not in self._cache:
            g = self.pool[(self.pool["request_type"] == request_type) & (self.pool["site"] == site)]
            if len(g) < 5:
                g = self.pool[self.pool["request_type"] == request_type]
            self._cache[key] = self._pick(g) if len(g) else None
        return self._cache[key]


def typical_message(email_body, request_type, site, pool, zero_code=None):
    """The typical-agent-message contestant; None when the pool is missing or has no message for this type.

    raw holds the ask with kind words (what the judge and the embedding see); raw_marked the marker version
    (what the kind-of-ask rules read).
    """
    if pool is None:
        return None
    start = time.perf_counter()
    marked = pool.typical_ask(request_type, site)
    if not marked:
        return None
    ask = kind_words(marked)
    return {
        "draft": _wrap(ask, email_body, zero_code),
        "question": ask,
        "raw": ask,
        "raw_marked": marked,
        "problems": [],
        "examples": 0,
        "seconds": round(time.perf_counter() - start, 3),
        "model": TYPICAL,
    }


def model_draft(email_body, subcategory, model, examples=None, options=None, zero_code=None):
    """A model's draft through draft.first_message(); an Ollama error becomes a fallback, never a crash."""
    try:
        return d.first_message(
            email_body, subcategory, zero_code, model=model, examples=examples, options=options
        )
    except Exception as error:  # noqa: BLE001  (a benchmark run must never stop on one ticket)
        return {
            "draft": None,
            "question": "",
            "raw": "",
            "problems": [f"ollama error: {type(error).__name__}"],
            "examples": 0,
            "seconds": 0.0,
            "model": model,
        }


class KindHints:
    """26 Nov test: the usual kind of question per (request type, site), else request type, else Subcategory.

    Learned from the learn tickets only: the agent's main kind of ask, by the same keyword rules as the score.
    """

    def __init__(self, learn, minimum=5):
        """learn: DataFrame with Subcategory, request_type, site, first_msg_masked (learn split only)."""
        kinds = learn["first_msg_masked"].map(lambda m: main_kind(reference_ask(m)[0]))
        known = learn.assign(kind=kinds)
        known = known[known["kind"] != "other"]
        self.by_type_site = self._usual(known, ["request_type", "site"], minimum)
        self.by_type = self._usual(known, ["request_type"], minimum)
        self.by_sub = self._usual(known, ["Subcategory"], minimum)

    @staticmethod
    def _usual(frame, keys, minimum):
        """{tuple of key values: most common kind} for groups with at least `minimum` tickets."""
        out = {}
        for key, group in frame.groupby(keys, dropna=False):
            key = key if isinstance(key, tuple) else (key,)
            if len(group) >= minimum:
                out[key] = group["kind"].value_counts().index[0]
        return out

    def hint(self, subcategory, request_type, site):
        """The usual kind as "name (plain words)", or None when no group has enough tickets."""
        kind = (
            self.by_type_site.get((request_type, site))
            or self.by_type.get((request_type,))
            or self.by_sub.get((subcategory,))
        )
        return f"{kind} ({d.KIND_CHOICES[kind]})" if kind else None


def model_draft_kind(
    email_body, subcategory, model, examples=None, hint=None, options=None, zero_code=None
):
    """26 Nov test: the model first picks the kind of question (with the usual kind as a hint), then writes."""
    if examples is None:
        masked = d.mask(email_body)[0]
        examples = d._examples(masked, subcategory) if subcategory else []
    with_kind = []
    for example_in, example_out in examples:
        ask = json.loads(example_out)["english"]
        with_kind.append((example_in, json.dumps({"kind": main_kind(ask), "english": ask})))
    try:
        return d.first_message(
            email_body,
            subcategory,
            zero_code,
            model=model,
            examples=with_kind,
            options=options,
            kind_mode=True,
            hint=hint,
        )
    except Exception as error:  # noqa: BLE001  (a benchmark run must never stop on one ticket)
        return {
            "draft": None,
            "question": "",
            "raw": "",
            "problems": [f"ollama error: {type(error).__name__}"],
            "examples": 0,
            "seconds": 0.0,
            "model": model,
        }


def warm_up(model, options=None):
    """One short call so the model is loaded before timing starts; errors are ignored."""
    with contextlib.suppress(Exception):
        d._ask_model(
            d.SYSTEM.format(task=d.TASK_ASK),
            [],
            "Subcategory: test\nEmail (values hidden):\nTest.",
            model=model,
            options=options,
        )

"""Scores of the message benchmark: how good is a drafted first message to the warehouse colleague?

Every draft is compared with the message the agent really sent for the same ticket (the answer key), with code:
  safe draft      the draft passed the safety check and invented no value (coverage)
  right ask       the draft asks for the same kind of action as the agent (keyword rules on both sides)
  values kept     the agent's values (codes, counts, dates, sites) are also in the draft (value recall)
  invented values values in the draft that are not in the email (must be 0)
  meaning         cosine similarity of the two asks (embedding model), rescaled between the unrelated-pair line (0)
                  and the human-pair line (1)
  length          words of the draft's ask minus words of the agent's ask; over the 3 sentences / 60 words rule
  judge           a second local model scores the draft 1 to 5, blind to the answer key and the contestant
Plan: CEVA_SSA_Message_Benchmark_Plan_2026-11-08.md. Only counts and percentages leave the laptop.
"""

import json
import math
import re
import statistics
import urllib.request

from ceva_helper import draft as d  # mask(), FINDER, GREETING, FORM_LINE, _english_value()
from ruler import SIGN_OFF  # the frozen 9 Nov sign-off rule (ruler.py), not the helper's newer one

# ---------------------------------------------------------------- the text unit: the ask, with kind words
MARKER = re.compile(r"<<([A-Z]+)_[A-Z]+>>")
KIND_WORDS = {
    "COUNT": "the count",
    "DATE": "the date",
    "ITEM": "the item",
    "EAN": "the code",
    "BSKU": "the code",
    "SITE": "the site",
    "REF": "the reference",
    "SIZE": "the size",
    "WEIGHT": "the weight",
    "NUMBER": "the number",
    "EMAIL": "the email address",
}
PRODUCT_LINE = re.compile(
    r"^(?=.*(?:<<|\d))[\s<>A-Z_,;:\-\.\d x]*$"
)  # markers, counts, punctuation; nothing else
GREETING_WORDS = re.compile(
    r"(?i)^\s*(?:hi|hello|hey|dear|good (?:morning|afternoon)|hoi|beste)\b\s*(?:all|team|everyone|there|colleagues|guys)?\s*"
)


def kind_words(text):
    """Replace every marker by its kind word: <<COUNT_A>> becomes "the count". Same words on both sides."""
    return MARKER.sub(lambda m: KIND_WORDS.get(m.group(1), "the value"), text or "")


def _is_form_line(s):
    """A form line has a short label (1 to 3 words) before the colon: "Locatie:", "Seller ID:", "Type verzoek:"."""
    if not d.FORM_LINE.match(s):
        return False
    return len(s.split(":", 1)[0].strip(" *-").split()) <= 3


def reference_ask(masked_message):
    """The ask of an agent message: no form lines, no pure product lines, no greeting, no sign-off.

    Gentler than draft.only_the_ask(): a line that holds a product marker AND words is kept, an ask that ends
    in a colon ("check the items below:") is kept, and a greeting is cut off instead of dropping its line.
    Returns (text, fell_back): when fewer than 4 words remain, the whole masked message is used and
    fell_back is True (the count is reported under the results table).
    """
    keep = []
    for line in (masked_message or "").split("\n"):
        s = line.strip()
        if not s or SIGN_OFF.match(s) or _is_form_line(s) or PRODUCT_LINE.match(s):
            continue
        if d.GREETING.match(s):
            s = s.split(",", 1)[1].strip() if "," in s else GREETING_WORDS.sub("", s).strip()
            if not s:
                continue
        keep.append(s)
    text = " ".join(keep)
    if len(text.split()) < 4:
        return (masked_message or "").strip(), True
    return text, False


# ---------------------------------------------------------------- values: kept and invented
VALUE_KINDS = ("EAN", "BSKU", "ITEM", "SITE", "DATE", "COUNT", "REF", "SIZE", "WEIGHT")
ENGLISH_DATE = re.compile(
    r"\b\d{1,2} (?:January|February|March|April|May|June|July|August|September|October|November|December|"
    r"Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)\b(?: \d{4})?"
)
ENGLISH_COUNT = re.compile(r"\b\d{1,5}(?= ?(?:pieces|piece|pcs|pc|units|unit|items|item)\b)")


def _norm(value):
    return re.sub(r"\s+", "", value).lower()


def _date_key(value):
    """One key for the same date in Dutch or English, long or short month ("3 oktober 2026", "3 October 2026", "3 Oct 2026")."""
    english = d._english_value("<<DATE_", value)
    return _norm(re.sub(r"[A-Za-z]+", lambda m: m.group()[:3], english))


def values_of(text, with_numbers=False, zero_code=None):
    """The values in a text as normalised strings: lower case, no spaces, decimal point, 3-letter months.

    draft.FINDER knows Dutch dates ("3 oktober 2026") and Dutch counts ("12 stuks"); the agents and the filled
    drafts write English ("3 October 2026", "12 pieces"), so those are read first and their digits are not
    counted as loose numbers.
    """
    text = text or ""
    found = set()
    spans = []
    for m in ENGLISH_DATE.finditer(text):
        found.add(_date_key(m.group()))
        spans.append(m.span())
    for m in ENGLISH_COUNT.finditer(text):
        found.add(_norm(m.group()))
        spans.append(m.span())
    for m in d.FINDER.finditer(text):
        kind, value = m.lastgroup, m.group()
        if any(a <= m.start() < b for a, b in spans):
            continue  # part of an English date or count already taken
        if kind not in VALUE_KINDS and not (with_numbers and kind == "NUMBER"):
            continue
        if zero_code and value == zero_code:
            continue
        if kind == "DATE":
            found.add(_date_key(value))
            continue
        value = value.replace(",", ".") if kind in ("SIZE", "WEIGHT", "NUMBER") else value
        found.add(_norm(value))
    return found


def value_recall(draft_text, reference_text, zero_code=None):
    """Share of the reference's values that are also in the draft; None when the reference has no value."""
    ref = values_of(reference_text, zero_code=zero_code)
    if not ref:
        return None
    return len(ref & values_of(draft_text, zero_code=zero_code)) / len(ref)


def invented_values(draft_text, email_body, extra="", zero_code=None):
    """Values in the draft that are in neither the email nor the extra text (title, history row). Must be empty."""
    allowed = values_of(f"{email_body}\n{extra}", with_numbers=True, zero_code=zero_code)
    return values_of(draft_text, with_numbers=True, zero_code=zero_code) - allowed


# ---------------------------------------------------------------- the kind of ask
KINDS = [
    (
        "still_in_warehouse",
        r"still in (?:the |our )?(?:warehouse|stock)|still (?:have|present|there)",
    ),
    ("search", r"\bsearch|look for|looking for|\bfind\b|locate|zoeken"),
    ("booking", r"booked|booking|book in|inbound|received|receipt|packlist|\basn\b"),
    ("photo", r"photo|picture|foto"),
    ("measure", r"measur|dimension|weigh|\bmeten"),
    ("relabel", r"sticker|relabel|\blabel"),
    ("count", r"\b(?:re)?count|physical|inventory|tellen|stock check"),
    ("return", r"\breturn|send (?:them |it |the items )?back"),
    ("information", r"more information|more info|let (?:me|us) know|can you tell|could you tell"),
]
KIND_NAMES = [k for k, _ in KINDS] + ["other"]


def ask_kinds(text):
    """The kinds of ask found in a text, in the order of their first appearance; [] when none is found."""
    low = MARKER.sub(
        " ", text or ""
    ).lower()  # markers out first: "<<COUNT_A>>" must not count as "count"
    found = []
    for kind, pattern in KINDS:
        m = re.search(pattern, low)
        if m:
            found.append((m.start(), kind))
    return [k for _, k in sorted(found)]


def main_kind(text):
    """The first kind found, or "other"."""
    kinds = ask_kinds(text)
    return kinds[0] if kinds else "other"


def ask_match(draft_kinds, label_kinds):
    """right: the label's main kind is among the draft's kinds; extra: kinds the draft asks that the label has not."""
    if not label_kinds:
        return None, sorted(set(draft_kinds))
    return label_kinds[0] in draft_kinds, sorted(set(draft_kinds) - set(label_kinds))


# ---------------------------------------------------------------- length
def words(text):
    """Number of words."""
    return len((text or "").split())


def sentences(text):
    """Number of sentences (split on . ! ?)."""
    return len([s for s in re.split(r"[.!?]+", text or "") if s.strip()])


def over_long(ask):
    """True when the ask breaks the 12 Oct rule: more than 3 sentences or more than 60 words."""
    return sentences(ask) > 3 or words(ask) > 60


# ---------------------------------------------------------------- meaning
def cosine(a, b):
    """Cosine similarity of two vectors (1 = same direction)."""
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    return float(dot / (na * nb)) if na and nb else 0.0


def stats(values):
    """Median and quartiles of a list of numbers (None when empty)."""
    vals = [v for v in values if v is not None]
    if not vals:
        return {"n": 0, "median": None, "q1": None, "q3": None, "mean": None}
    q = statistics.quantiles(vals, n=4) if len(vals) >= 2 else [vals[0], vals[0], vals[0]]
    return {
        "n": len(vals),
        "median": round(statistics.median(vals), 3),
        "q1": round(q[0], 3),
        "q3": round(q[2], 3),
        "mean": round(statistics.fmean(vals), 3),
    }


def rescale(value, floor_median, ceiling_median):
    """0 = like an unrelated pair, 1 = like two human messages for the same kind of case."""
    if value is None or floor_median is None or ceiling_median is None:
        return None
    if ceiling_median - floor_median < 1e-9:
        return None
    return round(float(value - floor_median) / float(ceiling_median - floor_median), 3)


def margin95(p, n):
    """Half-width of the 95% interval of a share p measured on n items."""
    return 1.96 * math.sqrt(p * (1 - p) / n) if n else None


# ---------------------------------------------------------------- the judge (a second local model, blind)
RUBRIC = """You rate ONE draft of the first message a CEVA Account Support agent sends to a warehouse colleague about a bol request.
You see the bol email (Dutch, all values hidden behind markers like <<COUNT_A>>), the subcategory, and the draft (English, same markers).
Do not judge the values inside the markers; code checks them. Judge the ask and the content, not the exact words: a different wording with the same ask is fine.
Score the draft from 1 to 5.
5 = Send as is. It asks exactly what the email asks (both things if the email asks two), gives the reason the email gives, is clear and polite, blames nobody, promises nothing, and has at most 3 sentences or 60 words.
4 = Small edit. Right ask and right reason; one small wording or length issue.
3 = Big edit. The ask is right, but the reason is missing, wrong or not in the email, or the text is vague or too long.
2 = Wrong. It asks for a different action than the email asks, or only one of two, or it blames someone, or promises something, or states a fact that is not in the email.
1 = Unusable. Empty, not English, not a request, or about something else.
Give the lowest score whose description fits.
Answer only as JSON: {"score": <1 to 5>, "reason": "<one short sentence>"}"""
USER_TEMPLATE = "Subcategory: {subcategory}\nEmail (values hidden):\n{email_masked}\nDraft (values hidden):\n{draft_ask_masked}"


def judge_one(email_masked, subcategory, draft_ask_masked, model, url, timeout=180, call_fn=None):
    """Score one draft 1 to 5 with a local model. Returns {"score": int or None, "reason": str}.

    call_fn(body) -> answer dict replaces the Ollama call in tests. A missing or out-of-range score is None,
    never clamped.
    """
    body = {
        "model": model,
        "messages": [
            {"role": "system", "content": RUBRIC},
            {
                "role": "user",
                "content": USER_TEMPLATE.format(
                    subcategory=subcategory or "unknown",
                    email_masked=(email_masked or "")[:1500],
                    draft_ask_masked=draft_ask_masked or "",
                ),
            },
        ],
        "stream": False,
        "format": {
            "type": "object",
            "properties": {"score": {"type": "integer"}, "reason": {"type": "string"}},
            "required": ["score", "reason"],
        },
        "options": {"temperature": 0, "seed": 42, "num_ctx": 4096, "num_predict": 200},
    }
    try:
        if call_fn is not None:
            answer = call_fn(body)
        else:
            # S310: the URL is our own local Ollama server from settings.py.
            request = urllib.request.Request(  # noqa: S310
                f"{url}/api/chat",
                data=json.dumps(body).encode("utf-8"),
                headers={"Content-Type": "application/json"},
            )
            with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310
                answer = json.loads(response.read())
        content = json.loads(answer["message"]["content"])
        score = content.get("score")
        if not isinstance(score, int) or not 1 <= score <= 5:
            return {"score": None, "reason": f"no valid score ({score!r})"}
        return {"score": score, "reason": str(content.get("reason", ""))[:200]}
    except Exception as error:  # a cut-off answer, a connection problem: counted as "judge failed"
        return {"score": None, "reason": f"judge failed ({type(error).__name__})"}


# ---------------------------------------------------------------- from per-draft rows to one row per contestant
def _share(hits, n):
    return round(100 * hits / n, 1) if n else None


def aggregate(rows, rules_name="rules"):
    """One summary per contestant from per-draft rows (dicts), in two views.

    Row fields: contestant, id, safe, right (True / False / None when the label is other), label_other,
    recall (float or None), invented (int), cosine, rescaled, at_human (bool or None), words_diff (int or None),
    over_long (bool), judge (int or None), seconds (float).
    System view: a failed model draft is replaced by the rules draft of the same ticket (what the agent would
    see), so every row has the same N. Model view: the safe drafts only (n shown).
    """
    rules_by_id = {r["id"]: r for r in rows if r["contestant"] == rules_name}
    out = {}
    by_contestant = {}
    for r in rows:
        by_contestant.setdefault(r["contestant"], []).append(r)
    for name, items in by_contestant.items():
        n_all = len(items)
        safe = [r for r in items if r["safe"]]
        system = [r if r["safe"] else rules_by_id.get(r["id"], r) for r in items]

        def view(group, n):
            labelled = [r for r in group if r.get("right") is not None]
            right = sum(1 for r in labelled if r["right"])
            recalls = [r["recall"] for r in group if r.get("recall") is not None]
            invented = sum(1 for r in group if r.get("invented"))
            at_human = [r["at_human"] for r in group if r.get("at_human") is not None]
            judged = [r["judge"] for r in group if r.get("judge") is not None]
            return {
                "n": n,
                "right_ask_of_labelled_pct": _share(right, len(labelled)),
                "right_ask_of_all_pct": _share(right, n),
                "labelled_n": len(labelled),
                "values_kept_mean_pct": round(100 * statistics.fmean(recalls), 1)
                if recalls
                else None,
                "values_kept_median_pct": round(100 * statistics.median(recalls), 1)
                if recalls
                else None,
                "values_kept_n": len(recalls),
                "invented_drafts": invented,
                "cosine_median": stats([r.get("cosine") for r in group])["median"],
                "rescaled_median": stats([r.get("rescaled") for r in group])["median"],
                "chrf_median": stats([r.get("chrf") for r in group])["median"],
                "rouge_l_median": stats([r.get("rouge_l") for r in group])["median"],
                "at_human_level_pct": _share(sum(at_human), len(at_human)) if at_human else None,
                "at_human_level_n": len(at_human),
                "judge_mean": round(statistics.fmean(judged), 2) if judged else None,
                "judge_4_or_5_pct": _share(sum(1 for j in judged if j >= 4), len(judged))
                if judged
                else None,
                "judge_n": len(judged),
            }

        secs = sorted(r["seconds"] for r in items if r.get("seconds") is not None)
        out[name] = {
            "N": n_all,
            "safe_pct": _share(len(safe), n_all),
            "safe_n": len(safe),
            "fallback_n": n_all - len(safe),
            "problem_kinds": _problem_kinds(items),
            "system_view": view(system, n_all),
            "model_view": view(safe, len(safe)),
            "words_diff_median": stats([r.get("words_diff") for r in safe])["median"],
            "over_long_pct": _share(sum(1 for r in safe if r.get("over_long")), len(safe)),
            "extra_asks_pct": _share(sum(1 for r in safe if r.get("extra")), len(safe)),
            "seconds_median": round(statistics.median(secs), 2) if secs else None,
            "seconds_p95": round(secs[min(len(secs) - 1, int(0.95 * len(secs)))], 2)
            if secs
            else None,
        }
    return out


def _problem_kinds(items):
    counts = {}
    for r in items:
        for p in r.get("problems", []) or []:
            key = p.split(":")[0].split("(")[0].strip()[:40]
            counts[key] = counts.get(key, 0) + 1
    return dict(sorted(counts.items(), key=lambda kv: -kv[1])[:5])


# ---------------------------------------------------------------- privacy: nothing but counts leaves the laptop
FORBIDDEN_KEYS = {
    "draft",
    "raw",
    "text",
    "email",
    "question",
    "reference",
    "body",
    "message",
    "reason",
}
PRIVACY = re.compile(
    r"(?<!\d)\d{13}(?!\d)|\bITEM\d{9}\b|\bM\d{4} ?\d{4}\b|[\w.+-]+@[\w-]+\.[\w.-]+"
)


def summary_only(obj, path="root"):
    """Raise when a summary holds a text column or a long string: results files hold counts only."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            if str(k).lower() in FORBIDDEN_KEYS:
                raise ValueError(f"text column in the summary: {path}.{k}")
            summary_only(v, f"{path}.{k}")
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            summary_only(v, f"{path}[{i}]")
    elif isinstance(obj, str) and len(obj) > 300:
        raise ValueError(f"long text in the summary: {path}")
    return True


def privacy_problems(text):
    """The matches of the privacy pattern in a text (13-digit numbers, ITEM tokens, Call Numbers, emails)."""
    return sorted(set(PRIVACY.findall(text or "")))

"""Draft the first message to the warehouse colleague.

PROTOTYPE: we have not decided yet which local model to use. Ministral 3 14B Instruct 2512 is the
model we use now (it replaced Qwen3-4B-Instruct-2507, which the 9 Nov results were measured with). It is one setting, CEVA_DRAFT_MODEL (see core/settings.py), so a test with another
model needs no code change. Using any model for drafts also needs CEVA's written OK (the BRD says
no model for drafts).

The local model (Ministral 3 14B in Ollama, offline; or, if CEVA_DRAFT_BACKEND is vllm, a model on a
local vLLM server such as Qwen3-8B, see decision 0008) writes ONLY the question and the reason. Rules copy the form lines
(location, seller or supplier, product lines) from the email under it. Values are hidden from the model behind
markers like <<COUNT_A>> and put back afterwards, so the model can never change or invent a number.
Nothing is sent: the agent reads, edits and sends the message.

The kind-first mode (first_message(..., kind_mode=True)) is a test: the model first picks one
kind of question from KIND_CHOICES and then writes. It is off by default, and no command or page
switches it on, so the helper writes the same drafts as before. Only our draft benchmark uses it.
"""

import http.client
import json
import re
import string
import time
import urllib.error
import urllib.request
from functools import lru_cache

import pandas as pd

from ceva_helper.core.pipeline import read_form
from ceva_helper.core.settings import (
    DRAFT_BACKEND,
    DRAFT_MODEL,
    DRAFT_TIMEOUT,
    FIRST_MESSAGE_FILE,
    vllm_url_for,
)
from ceva_helper.core.settings import OLLAMA_URL as SETTINGS_OLLAMA_URL
from ceva_helper.core.settings import VLLM_URL as SETTINGS_VLLM_URL

OLLAMA_URL = SETTINGS_OLLAMA_URL  # set with OLLAMA_URL (see settings.py)
VLLM_URL = SETTINGS_VLLM_URL  # set with VLLM_URL; only used when BACKEND is "vllm"
BACKEND = DRAFT_BACKEND  # set with CEVA_DRAFT_BACKEND: "ollama" (default) or "vllm" (decision 0008)
MODEL = DRAFT_MODEL  # set with CEVA_DRAFT_MODEL (see settings.py)
DATASET = FIRST_MESSAGE_FILE  # folder 11 under CEVA_DATA_DIR (see settings.py)

# ---------------------------------------------------------------- hide values
MONTHS = (
    "januari|februari|maart|april|mei|juni|juli|augustus|september|oktober|november|december|"
    "jan|feb|mrt|apr|jun|jul|aug|sep|sept|okt|nov|dec"
)
PATTERNS = [
    ("EMAIL", r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+"),
    ("BSKU", r"(?<!\d)29500\d{8}(?!\d)"),
    ("EAN", r"(?<!\d)\d{13}(?!\d)"),
    ("ITEM", r"\bITEM\d{9}\b"),
    ("SITE", r"(?i:\bBFC(?: ?XL)?(?: ?\d)?\b|\bBRC\b)"),
    (
        "DATE",
        rf"\b\d{{1,2}}[-/]\d{{1,2}}(?:[-/]\d{{2,4}})?\b(?! ?(?:stuks|stuk|st\b|pcs))"
        rf"|\b\d{{1,2}} (?i:{MONTHS})\b(?: \d{{4}})?",
    ),
    ("REF", r"\b[A-Z]{2,}-?\d{3,}\b"),
    (
        "SIZE",
        r"\b\d+(?:[.,]\d+)? ?[xX*] ?\d+(?:[.,]\d+)?(?: ?[xX*] ?\d+(?:[.,]\d+)?)?(?: ?(?:cm|mm)\b)?",
    ),
    ("WEIGHT", r"\b\d+(?:[.,]\d+)? ?(?:kg|gram|gr|g)\b"),
    ("COUNT", r"\b\d{1,5}(?= ?(?:stuks|stuk|st\b|pcs|x\b))"),
    ("NUMBER", r"\d+(?:[.,]\d+)?"),
]
FINDER = re.compile("|".join(f"(?P<{kind}>{pattern})" for kind, pattern in PATTERNS))
NAMES = re.compile(r"\b(?:PERSON|OPERATOR|NAME)_\d+\b")


def _letter(i):
    return (
        string.ascii_uppercase[i]
        if i < 26
        else _letter(i // 26 - 1) + string.ascii_uppercase[i % 26]
    )


def mask(text):
    """Hide numbers, dates, codes and the export's name codes (real names are not detected).

    Returns the masked text and {marker: real value}.
    """
    values = {}

    def replace(match):
        marker = f"<<{match.lastgroup}_{_letter(len(values))}>>"
        values[marker] = match.group()
        return marker

    return FINDER.sub(replace, NAMES.sub("[name]", text or "")), values


# ---------------------------------------------------------------- safety check and values back
NOT_ALLOWED = [
    "fault",
    "mistake",
    "blame",
    "guarantee",
    "promise",
    "refund",
    "today",
    "tomorrow",
    "yesterday",
    "stuks",
    "zending",
    "voorraad",
    "jullie",
    "niet",
]
ENGLISH_MONTHS = {
    "januari": "January",
    "februari": "February",
    "maart": "March",
    "april": "April",
    "mei": "May",
    "juni": "June",
    "juli": "July",
    "augustus": "August",
    "september": "September",
    "oktober": "October",
    "november": "November",
    "december": "December",
    "mrt": "Mar",
    "okt": "Oct",
    "sept": "Sep",
}


def safety_problems(sentence, values):
    """Only the rules that protect the agent: no invented markers, no digits, none of the blocked words."""
    problems = []
    new_markers = set(re.findall(r"<<[A-Z]+_[A-Z]+>>", sentence)) - set(values)
    if new_markers:
        problems.append(f"markers the model made up: {sorted(new_markers)}")
    if re.search(r"\d", sentence):
        problems.append("it contains a digit")
    for word in NOT_ALLOWED:
        if re.search(rf"\b{word}", sentence, re.IGNORECASE):
            problems.append(f"word not allowed: {word}")
    return problems


def _english_value(marker, value):
    if marker.startswith("<<DATE_"):
        return re.sub(
            r"[A-Za-z]+",
            lambda m: ENGLISH_MONTHS.get(m.group().lower(), m.group().capitalize()),
            value,
        )
    if marker.startswith(("<<SIZE_", "<<WEIGHT_")):
        return value.replace(",", ".")
    return value


def fill(text, values):
    """Put the real values back in place of their markers."""
    for marker, value in values.items():
        text = text.replace(marker, _english_value(marker, value))
    return text


# ---------------------------------------------------------------- the model call
SYSTEM = """You help a CEVA Account Support agent who writes the FIRST message to a warehouse colleague about a bol request.
You get the bol email with all values hidden behind markers like <<COUNT_A>>. The word in the marker tells you what kind of value it is.
Task: {task}
Rules:
- Use a marker only when the colleague needs that value, and copy it exactly. Never make up a new marker.
- Do not write any digits. Do not invent numbers, dates, names or codes.
- Do not promise anything. Do not blame anyone: never write fault or mistake.
- Write in English only.
Answer only as JSON: {{"english": "..."}}"""
TASK_ASK = (
    "Write 1 or 2 short, polite English sentences for the warehouse colleague. Ask for exactly what the "
    "email asks for: if it asks two things, ask both (at most two actions). Say why, using the reason "
    "given in the email. Do not add reasons the email does not give. Choose from: check if "
    "the items are still in the warehouse; search the stock location; check the inbound booking; take photos "
    "of the items; re-measure the item; relabel the item; count the stock; send the items back to the "
    "partner; give more information. Do NOT list the products, quantities, location or IDs: they are added "
    "below your text automatically, so never copy lines like 'Locatie: ...'. No greeting and no sign-off."
)
# ---------------------------------------------------------------- 26 Nov test: choose the kind of question first
KIND_CHOICES = {  # the same 9 kinds as the benchmark's keyword rules (scores.KINDS), plus "other"
    "still_in_warehouse": "check if the items are still in the warehouse",
    "search": "search the stock location",
    "booking": "check the inbound booking",
    "photo": "take photos of the items",
    "measure": "re-measure the item",
    "relabel": "relabel the item",
    "count": "count the stock",
    "return": "send the items back to the partner",
    "information": "give more information",
    "other": "something else the email asks for",
}
SYSTEM_KIND = SYSTEM.replace('{{"english": "..."}}', '{{"kind": "...", "english": "..."}}')
TASK_ASK_KIND = (
    "First choose the ONE main action the warehouse colleague must do, as 'kind', from this list: "
    + "; ".join(f"{k} = {v}" for k, v in KIND_CHOICES.items())
    + ". Under the email you see the usual kind for this kind of request: choose it, unless the email "
    "clearly asks for another action. Then write 1 or 2 short, polite English sentences in 'english' that "
    "ask for that action and say why, using the reason given in the email. Do not add reasons the email "
    "does not give. Do NOT list the products, quantities, location or IDs: they are added below your text "
    "automatically, so never copy lines like 'Locatie: ...'. No greeting and no sign-off."
)


def ollama_ready(model=MODEL):
    """Return True when the local Ollama server answers and has the model."""
    try:
        # S310: the URL is our own local Ollama server from settings.py.
        with urllib.request.urlopen(f"{OLLAMA_URL}/api/tags", timeout=3) as response:  # noqa: S310
            return any(m["name"] == model for m in json.loads(response.read())["models"])
    except Exception:
        return False


def _vllm_url(model):
    """The vLLM server that serves this model: its own address in CEVA_VLLM_SERVERS, else VLLM_URL."""
    return vllm_url_for(model, default=VLLM_URL).rstrip("/")


def vllm_ready(model=MODEL):
    """Return True when the local vLLM server answers and serves the model (/v1/models)."""
    try:
        # S310: the URL is our own local vLLM server from settings.py.
        with urllib.request.urlopen(f"{_vllm_url(model)}/v1/models", timeout=3) as response:  # noqa: S310
            return any(m["id"] == model for m in json.loads(response.read())["data"])
    except Exception:
        return False


def draft_ready(model=MODEL):
    """Return True when the server that writes the drafts (BACKEND) answers and has the model."""
    return vllm_ready(model) if BACKEND == "vllm" else ollama_ready(model)


def _answer_schema(want_kind):
    """The JSON the model must answer with: {"english"} or, in the kind-first test, {"kind", "english"}."""
    if not want_kind:
        return {
            "type": "object",
            "properties": {"english": {"type": "string"}},
            "required": ["english"],
        }
    return {
        "type": "object",
        "properties": {
            "kind": {"type": "string", "enum": list(KIND_CHOICES)},
            "english": {"type": "string"},
        },
        "required": ["kind", "english"],
    }


def _unpack(parsed, want_kind):
    """The sentence (and, in the kind-first test, the kind) out of the parsed JSON answer."""
    if want_kind:
        return parsed["english"], parsed["kind"]
    return parsed["english"]


# the Ollama options this helper sets, under the name vLLM knows them by in a chat request; the other
# Ollama options (num_ctx, num_gpu, num_batch) have no per-request twin: num_ctx is the server's
# --max-model-len, and the graphics card is chosen where the server starts
VLLM_OPTIONS = {
    "num_predict": "max_tokens",
    "temperature": "temperature",
    "seed": "seed",
    "top_p": "top_p",
}
THINK_BLOCK = re.compile(r"(?s)<think>.*?</think>")


def _ask_vllm(messages, model, options, details, want_kind):
    """One call to the local vLLM server (OpenAI-style /v1/chat/completions); same answer as Ollama's.

    Qwen3 thinks by default, so thinking is switched off in the request (chat_template_kwargs): the
    300 tokens must hold the JSON object only. A <think> block is cut out of the answer anyway, in case
    the server does not do it. The JSON shape is forced with response_format. details gets the same
    counts as for Ollama (finish_reason is done_reason, completion_tokens is eval_count, ...).
    """
    opts = {"temperature": 0, "seed": 42, "num_predict": 300}
    if options:
        opts.update(options)
    body = {
        "model": model,
        "messages": messages,
        "stream": False,
        "response_format": {
            "type": "json_schema",
            "json_schema": {"name": "draft", "strict": True, "schema": _answer_schema(want_kind)},
        },
    }
    body.update({VLLM_OPTIONS[name]: value for name, value in opts.items() if name in VLLM_OPTIONS})
    if "qwen3" in model.lower():  # only Qwen3 thinks (the Ministral 3 models never do)
        body["chat_template_kwargs"] = {"enable_thinking": False}
    # S310: the URL is our own local vLLM server from settings.py.
    request = urllib.request.Request(  # noqa: S310
        f"{_vllm_url(model)}/v1/chat/completions",
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=DRAFT_TIMEOUT) as response:  # noqa: S310
        answer = json.loads(response.read())
    choice = (answer.get("choices") or [{}])[0]
    message = choice.get("message") or {}
    content = message.get("content") or ""
    if details is not None:
        usage = answer.get("usage") or {}
        details.update(
            {
                "done_reason": choice.get("finish_reason"),
                "eval_count": usage.get("completion_tokens"),
                "prompt_eval_count": usage.get("prompt_tokens"),
                "content_chars": len(content),
                "thinking_chars": len(
                    message.get("reasoning_content") or message.get("reasoning") or ""
                ),
            }
        )
    return _unpack(json.loads(THINK_BLOCK.sub("", content).strip()), want_kind)


def _ask_model(system, examples, user, model=MODEL, options=None, details=None, want_kind=False):
    """One call to the local model; `options` (for example num_gpu 0) are added to the fixed defaults.

    Thinking is switched off for every model: the answer must be the JSON object only, inside num_predict.
    Checked 9 Nov 2026 on made-up emails: Qwen3-4B and Ministral 3 8B accept the flag (they never think),
    Gemma 4 E4B goes from 300 tokens of thinking and no answer to a 34-token answer in under a second.
    details: an optional dict that receives counts about the answer (done_reason, eval_count, prompt_eval_count,
    content_chars, thinking_chars), filled before the JSON is parsed, so a failed parse still leaves the counts.
    want_kind: the kind-first test; the answer must then also hold "kind" (one of KIND_CHOICES), and the
    function returns (english, kind) instead of english alone.
    """
    messages = [{"role": "system", "content": system}]
    for example_in, example_out in examples:
        messages += [
            {"role": "user", "content": example_in},
            {"role": "assistant", "content": example_out},
        ]
    messages.append({"role": "user", "content": user})
    if BACKEND == "vllm":  # decision 0008: the Ollama request below is not touched by this
        return _ask_vllm(messages, model, options, details, want_kind)
    opts = {"temperature": 0, "seed": 42, "num_ctx": 8192, "num_predict": 300}
    if options:
        opts.update(options)
    body = {
        "model": model,
        "messages": messages,
        "stream": False,
        "think": False,  # thinking off: Gemma 4 thinks by default in Ollama and spent all 300 tokens on it
        "format": _answer_schema(want_kind),
        "options": opts,
    }
    # S310: the URL is our own local Ollama server from settings.py.
    request = urllib.request.Request(  # noqa: S310
        f"{OLLAMA_URL}/api/chat",
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=DRAFT_TIMEOUT) as response:  # noqa: S310
        answer = json.loads(response.read())
    if details is not None:
        message = answer.get("message", {})
        details.update(
            {
                "done_reason": answer.get("done_reason"),
                "eval_count": answer.get("eval_count"),
                "prompt_eval_count": answer.get("prompt_eval_count"),
                "content_chars": len(message.get("content") or ""),
                "thinking_chars": len(message.get("thinking") or ""),
            }
        )
    return _unpack(json.loads(answer["message"]["content"]), want_kind)


# ---------------------------------------------------------------- examples: real agent questions from the learn tickets
GREETING = re.compile(r"(?i)^\s*(hi|hello|hey|dear|good (morning|afternoon)|hoi|beste)\b.*$")
# A sign-off line starts with a closing word. A line with only the hidden name "[name]" (and maybe a
# comma or a dot) is a sign-off too. A line that starts with "[name]" and goes on, like
# "[name], could you check ...?", is the question itself and is kept.
SIGN_OFF = re.compile(
    r"(?i)^\s*(?:(?:thanks|thank you|kind regards|regards|best|cheers|met vriendelijke groet|groet|bedankt)\b.*"
    r"|\[name\][\s,.!]*)$"
)
# FORM_LINE also matches "*Locatie: ..." lines
FORM_LINE = re.compile(r"^\s*[*\-]?\s*[A-Za-z][A-Za-z /().+&-]{1,45}\s*:")
PRODUCT = re.compile(r"<<(ITEM|EAN|BSKU)_[A-Z]+>>")
WORD = re.compile(r"[a-z]+|<<[a-z]+_[a-z]+>>")


def _words(text):
    return set(WORD.findall((text or "").lower()))


def only_the_ask(masked_message):
    """Keep only the question in an agent message: no greeting, sign-off, form or product lines."""
    keep = [
        line.strip()
        for line in (masked_message or "").split("\n")
        if line.strip()
        and not GREETING.match(line)
        and not SIGN_OFF.match(line)
        and not FORM_LINE.match(line)
        and not PRODUCT.search(line)
    ]
    return " ".join(keep)[:400]


@lru_cache(maxsize=1)
def _learn_by_subcategory():
    if not DATASET.exists():
        return {}
    learn = pd.read_parquet(
        DATASET, columns=["split", "Subcategory", "email_body_masked", "first_msg_masked"]
    )
    learn = learn[learn["split"] == "learn"].copy()
    learn["w"] = learn["email_body_masked"].map(_words)
    # list() first: dict() on a GroupBy object fails, because GroupBy has a .keys attribute
    return dict(list(learn.groupby("Subcategory")))


@lru_cache(maxsize=1)
def real_first_messages():
    """Call Number -> the agent's real first message to the colleague (for the comparison on screen)."""
    if not DATASET.exists():
        return {}
    d = pd.read_parquet(DATASET, columns=["Call Number", "first_msg"])
    return dict(zip(d["Call Number"], d["first_msg"], strict=False))


def _examples(email_masked, subcategory, k=3):
    pool = _learn_by_subcategory().get(subcategory)
    if pool is None or len(pool) == 0:
        return []
    w = _words(email_masked)
    overlap = pool["w"].map(lambda x: len(w & x) / len(w | x) if w and x else 0.0)
    examples = []
    for idx in overlap.sort_values(ascending=False).index[:10]:
        ask = only_the_ask(pool.at[idx, "first_msg_masked"])
        if len(ask.split()) >= 4:
            examples.append(
                (
                    f"Subcategory: {subcategory}\nEmail (values hidden):\n{pool.at[idx, 'email_body_masked'][:1200]}",
                    json.dumps({"english": ask}),
                )
            )
        if len(examples) == k:
            break
    return examples


# ---------------------------------------------------------------- the block the agent copies + the whole message
def form_block(email_body, zero_code=None):
    """Location, seller or supplier, and every product line, copied from the email as they are."""
    form = read_form(email_body)
    lines = [
        form[f]["evidence"] for f in ["location", "seller_id", "owner", "supplier"] if f in form
    ]
    previous = ""
    for line in email_body.split("\n"):
        codes = [c for c in re.findall(r"ITEM\d{9}|(?<!\d)\d{13}(?!\d)", line) if c != zero_code]
        if codes and line.strip() not in lines:
            if (
                re.match(r"^\s*[A-Za-z][A-Za-z /().+&-]{1,45}:\s*$", previous)
                and previous.strip() not in lines
            ):
                lines.append(previous.strip())
            lines.append(line.strip())
        if line.strip():
            previous = line
    return "\n".join(lines[:30])


def first_message(
    email_body,
    subcategory=None,
    zero_code=None,
    model=MODEL,
    examples=None,
    options=None,
    kind_mode=False,
    hint=None,
):
    """Draft the first message to the warehouse colleague. Returns a dict; 'draft' is None if there is no safe draft.

    model: the Ollama tag (default MODEL). examples: a list of (input, output) pairs to use as is; None means the
    real agent examples from folder 11 (today's behaviour); [] means no examples. options: extra Ollama options.
    The dict also holds 'raw' (the model's masked sentence, "" when the model gave none) and 'model'.
    kind_mode: the kind-first test, off by default (then the request is exactly the one without it). When on,
    the model first picks a kind of question from KIND_CHOICES, the dict also holds 'kind', and hint (the usual
    kind for this request, as text) goes under the email. The safety check and the form lines stay the same.
    """
    start = time.perf_counter()
    masked, values = mask(email_body)
    if examples is None:
        examples = _examples(masked, subcategory) if subcategory else []
    user = f"Subcategory: {subcategory or 'unknown'}\nEmail (values hidden):\n{masked[:1500]}"
    if kind_mode and hint:
        user += f"\nUsual kind for this request: {hint}"
    result = {
        "draft": None,
        "question": "",
        "raw": "",
        "problems": [],
        "examples": len(examples),
        "seconds": 0.0,
        "model": model,
    }
    counts = {}
    try:
        if kind_mode:
            raw, result["kind"] = _ask_model(
                SYSTEM_KIND.format(task=TASK_ASK_KIND),
                examples,
                user,
                model=model,
                options=options,
                details=counts,
                want_kind=True,
            )
        else:
            raw = _ask_model(
                SYSTEM.format(task=TASK_ASK),
                examples,
                user,
                model=model,
                options=options,
                details=counts,
            )
    except (json.JSONDecodeError, KeyError):
        # no readable JSON with an english field: usually the token limit (done_reason length); keep the counts
        result["problems"] = ["the model's answer was cut off"]
        result["answer_counts"] = counts
    except (OSError, http.client.HTTPException) as error:  # URLError and TimeoutError are OSErrors
        result["problems"] = [f"the model did not answer ({getattr(error, 'code', '') or error})"]
    else:
        result["raw"] = raw
        problems = safety_problems(raw, values)
        if problems:
            result["problems"] = problems
        else:
            question = fill(raw, values)
            # safety cut: if the model still copied a form line into its question, keep only the text before it
            question = re.split(
                r"\s*[*\-]?\s*\b(?:Locatie|Location|Seller ID|Owner|Leverancier|Supplier ID|"
                r"Supplier|EAN/SKU)\s*:",
                question,
            )[0].strip()
            block = form_block(email_body, zero_code)
            result["question"] = question
            result["draft"] = (
                "Hi,\n\n" + question + ("\n\n" + block if block else "") + "\n\nThanks"
            )
    result["seconds"] = round(time.perf_counter() - start, 1)
    return result

"""Tests of the message benchmark (research/benchmark_messages): made-up text only, no Ollama.

The models are replaced by small deterministic functions; the embeddings by fake vectors.
"""

import io
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

# the benchmark files: research/benchmark_messages is on the pytest pythonpath (pyproject.toml)
import contestants
import ruler
import run_benchmark
import scores
from ceva_helper import draft

MADE_UP = Path(__file__).resolve().parents[1] / "benchmark_messages" / "data" / "made_up_set.json"


# ================================================================ the text unit
def test_kind_words_replaces_every_marker():
    assert (
        scores.kind_words("Re-measure <<EAN_A>> and <<COUNT_B>> by <<DATE_C>>")
        == "Re-measure the code and the count by the date"
    )
    assert scores.kind_words("") == ""


def test_reference_ask_keeps_the_ask_and_drops_form_and_product_lines():
    msg = "Hi team, could you re-measure <<EAN_A>>? The size is wrong.\nLocatie: <<SITE_A>>\nSeller ID: <<NUMBER_A>>\n<<EAN_A>>\nThanks"
    text, fell_back = scores.reference_ask(msg)
    assert text == "could you re-measure <<EAN_A>>? The size is wrong."
    assert fell_back is False


def test_reference_ask_falls_back_when_too_short():
    text, fell_back = scores.reference_ask("Hi,\nPlease check.\nThanks")
    assert fell_back is True
    assert "Please check." in text


def test_reference_ask_keeps_colon_asks_and_greetings_without_comma():
    text, fell = scores.reference_ask("Could you please check the items below:\n<<EAN_A>>\nThanks")
    assert text == "Could you please check the items below:" and fell is False
    text, fell = scores.reference_ask(
        "Hi all can you please count the stock of this item\nThe numbers differ.\nThanks"
    )
    assert text.startswith("can you please count the stock") and fell is False
    assert (
        scores.reference_ask("PLEASE CHECK THIS ITEM AGAIN\nThanks")[0]
        == "PLEASE CHECK THIS ITEM AGAIN"
    )


# ================================================================ values
def test_values_of_traps():
    text = "Delivered 12 stuks on 3 oktober 2026, size 30 x 20 x 10 cm, 12,5 kg, BFC XL and BFC2, EAN 2222222222201, twice 2222222222201"
    vals = scores.values_of(text)
    assert "2222222222201" in vals  # once, a set
    assert "bfcxl" in vals and "bfc2" in vals
    assert any(v.startswith("12.5") for v in vals)  # decimal comma to point
    assert any(v == "3oct2026" for v in vals)  # Dutch month, English 3-letter key


def test_value_recall_and_none_without_values():
    ref = "Please count 12 pieces of 2222222222201 at BFC2."
    assert scores.value_recall("Could you count 12 pieces of 2222222222201 at BFC2?", ref) == 1.0
    assert scores.value_recall("Could you count the items at BFC2?", ref) == pytest.approx(
        1 / 3
    )  # 12 pieces, the code and the site: 3 values
    assert scores.value_recall("anything", "no values here") is None


def test_invented_values():
    email = "Aantal: 4 stuks\nEAN: 2222222222203\nLocatie: BFC2"
    assert scores.invented_values("Please count 4 pieces of 2222222222203 at BFC2.", email) == set()
    bad = scores.invented_values("Please count 6 pieces of 2222222222203 at BFC2.", email)
    assert bad and any("6" in v for v in bad)
    assert scores.invented_values("Check 2222222222299 please", email) == {"2222222222299"}
    # an English date in the draft equals the Dutch date in the email: not invented
    assert (
        scores.invented_values("Delivered on 3 October 2026.", "Geleverd op 3 oktober 2026.")
        == set()
    )
    assert scores.values_of("on 28 October 2026") == {"28oct2026"}
    assert (
        scores.values_of("3 Sept 2026")
        == scores.values_of("3 sept 2026")
        == scores.values_of("3 september 2026")
    )
    assert scores.values_of("delivered 12 pieces and 3 units") == {"12", "3"}


# ================================================================ the kind of ask
def test_ask_kinds_order_and_match():
    assert scores.ask_kinds("Could you check the inbound booking and count the stock?") == [
        "booking",
        "count",
    ]
    assert scores.ask_kinds("Please re-measure the item.") == ["measure"]
    assert scores.ask_kinds("Could you please check this?") == []
    # marker names are not asks: <<COUNT_A>> is not "count", <<WEIGHT_A>> is not "measure"
    assert scores.ask_kinds(
        "Bol says <<COUNT_A>> pcs were delivered on <<DATE_A>>, could you search the location?"
    ) == ["search"]
    assert scores.ask_kinds("Could you check <<WEIGHT_A>> and <<COUNT_A>> of <<EAN_A>>?") == []
    assert scores.main_kind("") == "other"
    assert scores.ask_match(["measure"], ["measure"]) == (True, [])
    assert scores.ask_match(["search", "photo"], ["booking"]) == (False, ["photo", "search"])
    assert scores.ask_match(["search"], []) == (None, ["search"])


def test_length_rules():
    assert scores.over_long("One. Two. Three. Four.") is True
    assert scores.over_long("Could you count the stock? The system differs.") is False
    assert scores.words("a b c") == 3


# ================================================================ meaning
def test_cosine_rescale_and_margin():
    assert scores.cosine([1, 0], [1, 0]) == pytest.approx(1.0)
    assert scores.cosine([1, 0], [0, 1]) == pytest.approx(0.0)
    assert scores.rescale(0.7, 0.4, 0.8) == pytest.approx(0.75)
    assert scores.rescale(0.4, 0.4, 0.8) == 0.0 and scores.rescale(0.8, 0.4, 0.8) == 1.0
    assert scores.rescale(0.5, 0.4, 0.4) is None
    assert scores.margin95(0.5, 30) == pytest.approx(0.179, abs=0.001)
    assert scores.margin95(0.5, 2802) == pytest.approx(0.0185, abs=0.001)


def test_stats():
    s = scores.stats([0.2, 0.4, 0.6, 0.8])
    assert s["n"] == 4 and s["median"] == 0.5
    assert scores.stats([])["median"] is None


# ================================================================ the judge
def test_judge_one_with_fake_answers():
    good = lambda body: {"message": {"content": json.dumps({"score": 4, "reason": "fine"})}}  # noqa: E731
    out = scores.judge_one(
        "email", "Sub", "Could you count?", "judge", "http://127.0.0.1:1", call_fn=good
    )
    assert out == {"score": 4, "reason": "fine"}
    seven = lambda body: {"message": {"content": json.dumps({"score": 7, "reason": "x"})}}  # noqa: E731
    assert scores.judge_one("e", "S", "d", "j", "u", call_fn=seven)["score"] is None
    broken = lambda body: {"message": {"content": "not json"}}  # noqa: E731
    assert scores.judge_one("e", "S", "d", "j", "u", call_fn=broken)["score"] is None


def test_judge_request_is_blind():
    seen = {}

    def spy(body):
        seen.update(body)
        return {"message": {"content": json.dumps({"score": 5, "reason": "ok"})}}

    scores.judge_one("email text", "Surplus", "the draft ask", "judge", "u", call_fn=spy)
    user = seen["messages"][1]["content"]
    assert "the draft ask" in user and "email text" in user
    assert "qwen" not in user.lower() and "reference" not in user.lower()
    assert seen["options"]["temperature"] == 0


# ================================================================ aggregate and privacy
def rows_for(contestant, safe_flags, rights):
    return [
        {
            "contestant": contestant,
            "id": f"T{i}",
            "safe": s,
            "right": r,
            "recall": 1.0 if s else None,
            "invented": 0,
            "cosine": 0.8,
            "rescaled": 1.1 if s else None,
            "at_human": True if s else None,
            "words_diff": 0,
            "over_long": False,
            "judge": 4 if s else None,
            "seconds": 1.0,
            "problems": [] if s else ["cut off"],
        }
        for i, (s, r) in enumerate(zip(safe_flags, rights, strict=True))
    ]


def test_aggregate_system_and_model_views():
    rules = rows_for("rules", [True, True, True, True], [True, False, False, True])
    model = rows_for("m", [True, True, True, False], [True, True, False, None])
    table = scores.aggregate(rules + model, rules_name="rules")
    m = table["m"]
    assert m["N"] == 4 and m["safe_n"] == 3 and m["safe_pct"] == 75.0
    # system view: the failed 4th draft takes the rules row (right=True) -> 3 right of 4
    assert m["system_view"]["right_ask_of_all_pct"] == 75.0
    # model view: 3 safe drafts, 2 right -> 66.7
    assert m["model_view"]["right_ask_of_labelled_pct"] == 66.7
    assert m["model_view"]["n"] == 3
    assert table["rules"]["system_view"]["right_ask_of_all_pct"] == 50.0
    assert m["problem_kinds"] == {"cut off": 1}


def test_summary_only_and_privacy():
    scores.summary_only({"a": {"safe_pct": 75.0, "n": 4}})
    with pytest.raises(ValueError):
        scores.summary_only({"a": {"draft": "text"}})
    with pytest.raises(ValueError):
        scores.summary_only({"a": "x" * 400})
    assert scores.privacy_problems(
        "EAN 2222222222201 and ITEM000000001 and M1234 5678 and a@b.nl"
    ) == sorted({"2222222222201", "ITEM000000001", "M1234 5678", "a@b.nl"})
    assert scores.privacy_problems("safe 75.0 percent") == []


# ================================================================ contestants
def test_rules_draft_shape():
    email = "Type verzoek: Surplus\nLocatie: BFC2\nSeller ID: 400321\nEAN: 2222222222204\nProbleembeschrijving: 8 stuks te veel ingeboekt."
    r = contestants.rules_draft(email, "Surplus")
    assert r["draft"].startswith("Hi,") and r["draft"].rstrip().endswith("Thanks")
    assert r["raw"] == contestants.FIXED_ASK["Surplus"]
    assert not any(ch.isdigit() for ch in r["raw"])
    assert "8 stuks te veel ingeboekt" in r["question"]  # the email's own words are quoted
    assert "Locatie: BFC2" in r["draft"]
    assert r["problems"] == [] and r["model"] == "rules"
    assert contestants.fixed_ask("Unknown thing") == contestants.DEFAULT_ASK


def test_problem_text_never_cuts_inside_a_value():
    body = "Probleembeschrijving: " + "woord " * 118 + "2222222222299 en nog meer tekst."
    full = contestants.problem_text(body, limit=100000)
    cut = contestants.problem_text(body, limit=600)
    assert scores.values_of(cut, with_numbers=True) <= scores.values_of(full, with_numbers=True)
    assert "22222222222" not in cut or "2222222222299" in cut


def test_typical_pool_picks_the_central_message():
    pool = pd.DataFrame(
        {
            "request_type": ["Hermeting"] * 5,
            "site": ["BFC2"] * 5,
            "msg_time": pd.date_range("2026-01-01", periods=5, freq="D"),
            "first_msg_masked": [
                "Hi,\nCould you re-measure <<EAN_A>> please? The size is wrong.\nThanks",
                "Hi,\nCould you please re-measure <<EAN_A>>? The size in the system is wrong.\nThanks",
                "Hi,\nCan you measure <<EAN_A>> again, the size is wrong.\nThanks",
                "Hi,\nSomething completely different about an invoice.\nThanks",
                "Hi,\nCould you re-measure this item? The size seems wrong.\nThanks",
            ],
        }
    )
    tp = contestants.TypicalPool(pool)
    ask = tp.typical_ask("Hermeting", "BFC2")
    assert "measure" in ask.lower() and "<<" in ask  # markers kept for the kind-of-ask rules
    assert tp.typical_ask("Hermeting", "OTHER SITE") == ask  # falls back to the request type
    msg = contestants.typical_message("body", "Hermeting", "BFC2", tp)
    assert (
        "<<" not in msg["raw"] and msg["raw_marked"] == ask
    )  # kind words for the judge and the embedding
    assert contestants.typical_message("body", "Hermeting", "BFC2", None) is None


def test_model_draft_never_crashes(monkeypatch):
    def boom(*args, **kwargs):
        raise RuntimeError("no model")

    monkeypatch.setattr(draft, "first_message", boom)
    r = contestants.model_draft("email", "Surplus", "some-model")
    assert r["draft"] is None and r["problems"] == ["ollama error: RuntimeError"]


# ================================================================ draft.py additions
class FakeResponse(io.BytesIO):
    """A urlopen() answer with the context manager the code uses."""

    def __enter__(self):
        """Enter the with block."""
        return self

    def __exit__(self, *exc):
        """Leave the with block."""
        return False


def test_first_message_sends_model_and_examples(monkeypatch):
    sent = {}

    def fake_urlopen(request, timeout=0):
        sent["body"] = json.loads(request.data)
        answer = {
            "message": {
                "content": json.dumps(
                    {"english": "Could you please re-measure <<EAN_A>>? The size is wrong."}
                )
            }
        }
        return FakeResponse(json.dumps(answer).encode())

    monkeypatch.setattr(draft.urllib.request, "urlopen", fake_urlopen)
    email = "EAN: 2222222222201\nType verzoek: Hermeting\nLocatie: BFC2\nDe maat klopt niet."
    examples = [
        (
            "Subcategory: X\nEmail (values hidden):\nmade-up",
            json.dumps({"english": "Could you re-measure it?"}),
        )
    ]
    r = draft.first_message(
        email, "Hermetingsverzoek", model="fake-model", examples=examples, options={"num_gpu": 0}
    )
    assert sent["body"]["model"] == "fake-model"
    assert sent["body"]["options"]["num_gpu"] == 0 and sent["body"]["options"]["temperature"] == 0
    assert len(sent["body"]["messages"]) == 4  # system, example in, example out, user
    assert r["examples"] == 1 and r["model"] == "fake-model"
    assert r["raw"].startswith("Could you please re-measure <<EAN_A>>")
    assert "2222222222201" in r["draft"]  # the value went back in
    assert r["problems"] == []


def test_first_message_with_no_examples_never_opens_the_dataset(monkeypatch):
    def fake_urlopen(request, timeout=0):
        body = json.loads(request.data)
        assert len(body["messages"]) == 2  # system + user only
        return FakeResponse(
            json.dumps(
                {"message": {"content": json.dumps({"english": "Could you count the stock?"})}}
            ).encode()
        )

    monkeypatch.setattr(draft.urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(
        draft, "_examples", lambda *a, **k: pytest.fail("dataset examples were asked for")
    )
    r = draft.first_message(
        "Type verzoek: Voorraadcontrole\nLocatie: BFC1", "Correctie verzoek", examples=[]
    )
    assert r["draft"] is not None and r["examples"] == 0


def test_first_message_still_blocks_a_digit(monkeypatch):
    def fake_urlopen(request, timeout=0):
        return FakeResponse(
            json.dumps(
                {"message": {"content": json.dumps({"english": "Please count 12 pieces."})}}
            ).encode()
        )

    monkeypatch.setattr(draft.urllib.request, "urlopen", fake_urlopen)
    r = draft.first_message("Aantal: 12 stuks", "Correctie verzoek", examples=[])
    assert r["draft"] is None and any("digit" in p for p in r["problems"])
    assert r["raw"] == "Please count 12 pieces."


# ================================================================ end to end on the made-up set, everything fake
def fake_embed(texts):
    """A 4-number vector per text: counts of a few words, so related asks are close."""
    out = []
    for t in texts:
        low = t.lower()
        out.append(
            [
                1.0 + low.count("measur") + low.count("weigh"),
                1.0 + low.count("search") + low.count("look"),
                1.0 + low.count("booking") + low.count("inbound"),
                1.0 + low.count("count") + low.count("relabel"),
            ]
        )
    return np.array(out, dtype=np.float32)


def fake_draft(item, tag):
    ask = {
        "Hermetingsverzoek": "Could you please re-measure <<EAN_A>>? The system size is wrong.",
        "Missende items": "Could you please search the stock location? The delivery is not in stock.",
        "Surplus": "Could you please check the inbound booking? Too many pieces were booked.",
        "Omstickerverzoek": "Could you please relabel the item? The label is wrong.",
        "Correctie verzoek": "Could you please count the stock? The numbers differ.",
        "Informatievoorziening": "Could you please let us know the status? The partner asks for more information.",
    }[item["subcategory"]]
    masked, values = draft.mask(item["email_body"])
    if item["id"] == "MU-008":  # one draft fails the safety check (a digit)
        return {
            "draft": None,
            "question": "",
            "raw": "Please weigh 12 kg again.",
            "problems": ["it contains a digit"],
            "examples": 3,
            "seconds": 0.5,
            "model": tag,
        }
    return {
        "draft": "Hi,\n\n"
        + draft.fill(ask, values)
        + "\n\n"
        + draft.form_block(item["email_body"])
        + "\n\nThanks",
        "question": ask,
        "raw": ask,
        "problems": [],
        "examples": 3,
        "seconds": 0.5,
        "model": tag,
    }


def fake_judge(body):
    return {"message": {"content": json.dumps({"score": 4, "reason": "made-up judge"})}}


def test_end_to_end_made_up(tmp_path):
    summary = run_benchmark.main(
        [
            "--data",
            str(MADE_UP),
            "--contestants",
            "rules",
            "qwen3-4b",
            "--out",
            str(tmp_path / "out"),
            "--results-dir",
            str(tmp_path),
            "--judge-sample",
            "8",
        ],
        draft_fn=fake_draft,
        embed_fn=fake_embed,
        judge_call=fake_judge,
    )
    assert summary["tickets"] == 8
    assert set(summary["contestants"]) == {"rules", "qwen3-4b", "human2"}
    q = summary["contestants"]["qwen3-4b"]
    assert q["N"] == 8 and q["safe_n"] == 7 and q["fallback_n"] == 1
    assert q["system_view"]["n"] == 8 and q["model_view"]["n"] == 7
    assert q["system_view"]["invented_drafts"] == 0
    # word overlap next to meaning: the second human is closer to the first than the fixed rules sentence
    h2, ru = (
        summary["contestants"]["human2"]["model_view"],
        summary["contestants"]["rules"]["model_view"],
    )
    assert h2["chrf_median"] > ru["chrf_median"] and h2["rouge_l_median"] > ru["rouge_l_median"]
    assert (
        summary["ceiling_human_pairs"]["pairs"] == 8
        and summary["ceiling_human_pairs"]["pairs_total"] == 8
    )
    assert summary["sample"]["kind"] == "all tickets of the made-up set" and "ai_ok" in summary
    assert summary["judge"]["model"] == "llama3.1:8b" and q["system_view"]["judge_n"] >= 7
    files = sorted(p.name for p in tmp_path.glob("results_made_up_*"))
    assert len(files) == 2
    md = (tmp_path / files[1]).read_text(encoding="utf-8")
    assert "| rules |" in md and "| qwen3-4b |" in md and "| human2 |" in md
    text = json.dumps(summary)
    assert scores.privacy_problems(text) == [] and scores.privacy_problems(md) == []
    for it in json.loads(MADE_UP.read_text(encoding="utf-8")):
        assert it["email_body"][:40] not in text and it["reference_1"][:40] not in md
    assert (tmp_path / "out").exists()
    # a second run makes no new drafts (everything from the cache)
    calls = []

    def counting_draft(item, tag):
        calls.append(item["id"])
        return fake_draft(item, tag)

    run_benchmark.main(
        [
            "--data",
            str(MADE_UP),
            "--contestants",
            "rules",
            "qwen3-4b",
            "--out",
            str(tmp_path / "out"),
            "--results-dir",
            str(tmp_path),
            "--judge-sample",
            "8",
        ],
        draft_fn=counting_draft,
        embed_fn=fake_embed,
        judge_call=fake_judge,
    )
    assert calls == []


def test_made_up_set_is_well_formed():
    items = json.loads(MADE_UP.read_text(encoding="utf-8"))
    assert len(items) >= 8
    for it in items:
        assert it["ask_kinds"] and set(it["ask_kinds"]) <= set(scores.KIND_NAMES)
        assert scores.values_of(it["email_body"])  # every email has a value to keep
        assert "PERSON_" not in it["email_body"] and "OPERATOR_" not in it["reference_1"]
        masked_ask = scores.reference_ask(draft.mask(it["reference_1"])[0])[
            0
        ]  # the path load_real uses
        assert (
            scores.ask_kinds(masked_ask)[0] == it["ask_kinds"][0]
        )  # the label matches the reference


# ================================================================ the judge cache notices a changed draft (9 Nov 2026)
def test_judged_already_checks_the_text():
    assert run_benchmark.judged_already(None, "ask") is False
    # a record from before the fingerprint existed counts as valid
    assert run_benchmark.judged_already({"score": 4}, "ask") is True
    rec = {"score": 4, "text_hash": run_benchmark.text_fingerprint("ask")}
    assert run_benchmark.judged_already(rec, "ask") is True
    assert run_benchmark.judged_already(rec, "another ask") is False


def test_model_request_has_thinking_off(monkeypatch):
    """Gemma 4 thinks by default in Ollama and used the whole token budget on it: every request says think false."""
    sent = {}

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return json.dumps(
                {"message": {"content": json.dumps({"english": "Count the stock"})}}
            ).encode()

    def fake_urlopen(request, timeout=0):
        sent.update(json.loads(request.data))
        return FakeResponse()

    monkeypatch.setattr(draft.urllib.request, "urlopen", fake_urlopen)
    out = draft._ask_model("system", [], "user", model="made-up-model")
    assert out == "Count the stock"
    assert sent["think"] is False
    assert sent["options"]["num_predict"] == 300 and sent["options"]["temperature"] == 0


def test_cut_off_answer_keeps_the_counts(monkeypatch):
    """A truncated answer is labelled cut off and the counts (done_reason, tokens) are stored, nothing else."""

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return json.dumps(
                {
                    "message": {
                        "content": '{"english": "Could you count the',
                        "thinking": "x" * 900,
                    },
                    "done_reason": "length",
                    "eval_count": 300,
                    "prompt_eval_count": 410,
                }
            ).encode()

    monkeypatch.setattr(draft.urllib.request, "urlopen", lambda request, timeout=0: FakeResponse())
    out = draft.first_message(
        "Type verzoek: Voorraadcontrole\nLocatie: BFC2\nEAN: 8712345678901\nAantal: 4\nProbleem: made-up",
        "Voorraadcontrole",
        model="made-up-model",
        examples=[],
    )
    assert out["draft"] is None and out["problems"] == ["the model's answer was cut off"]
    assert out["answer_counts"]["done_reason"] == "length"
    assert out["answer_counts"]["eval_count"] == 300
    assert out["answer_counts"]["thinking_chars"] == 900
    assert out["answer_counts"]["content_chars"] == len('{"english": "Could you count the')


# ================================================================ the frozen ruler (ruler.py)
NINE_NOV_SIGN_OFF = r"(?i)^\s*(thanks|thank you|kind regards|regards|best|cheers|met vriendelijke groet|groet|bedankt|\[name\])\b.*$"


def test_the_ruler_keeps_the_9_nov_sign_off_rule():
    assert ruler.SIGN_OFF.pattern == NINE_NOV_SIGN_OFF
    assert (
        scores.SIGN_OFF is ruler.SIGN_OFF
    )  # the score uses the frozen copy, not the helper's rule


def test_the_ruler_differs_from_the_helper_only_on_a_lone_name_line():
    # the helper's newer rule drops a line with only "[name]"; the 9 Nov ruler keeps it
    assert draft.SIGN_OFF.match("[name]") and not ruler.SIGN_OFF.match("[name]")
    for line in ["Thanks", "Kind regards,", "Met vriendelijke groet", "Best, the team"]:
        assert bool(draft.SIGN_OFF.match(line)) == bool(ruler.SIGN_OFF.match(line))
    text, fell = scores.reference_ask("Could you please re-measure this item for us?\n[name]")
    assert text == "Could you please re-measure this item for us? [name]" and fell is False


# ================================================================ the kind-first test (26 Nov)
def test_the_helper_offers_the_same_kinds_as_the_ruler():
    assert list(draft.KIND_CHOICES) == scores.KIND_NAMES


def made_up_learn():
    """Made-up learn messages: 5 measure asks at BFC2, 5 count asks at BFC XL, 5 photo asks elsewhere."""
    rows = []
    for i in range(5):
        rows.append(
            (
                "Hermetingsverzoek",
                "Hermeting",
                "BFC2",
                "Hi,\nCould you re-measure this item?\nThanks",
            )
        )
        rows.append(
            (
                "Voorraadcontrole",
                "Voorraad",
                "BFC XL",
                "Hi,\nCould you count the stock again?\nThanks",
            )
        )
        rows.append(
            ("Surplus", "Surplus", f"SITE {i}", "Hi,\nCould you take a photo of the boxes?\nThanks")
        )
    return pd.DataFrame(rows, columns=["Subcategory", "request_type", "site", "first_msg_masked"])


def test_kind_hints_use_type_and_site_then_type_then_subcategory():
    hints = contestants.KindHints(made_up_learn())
    assert hints.hint("Hermetingsverzoek", "Hermeting", "BFC2") == "measure (re-measure the item)"
    assert hints.hint("Voorraadcontrole", "Voorraad", "OTHER SITE") == "count (count the stock)"
    # each Surplus site has only 1 ticket, the request type has 5: the type decides
    assert hints.hint("Surplus", "Surplus", "SITE 0") == "photo (take photos of the items)"
    assert hints.hint("Surplus", "Unknown type", "SITE 9") == "photo (take photos of the items)"
    assert hints.hint("Unknown", "Unknown type", "SITE 9") is None


def test_kind_hints_need_enough_tickets():
    hints = contestants.KindHints(made_up_learn(), minimum=6)
    assert hints.hint("Hermetingsverzoek", "Hermeting", "BFC2") is None


def test_model_draft_kind_switches_kind_mode_on_and_adds_the_kind_to_the_examples(monkeypatch):
    seen = {}

    def fake_first_message(*args, **kwargs):
        seen["args"], seen["kwargs"] = args, kwargs
        return {"draft": "made-up", "kind": "count"}

    monkeypatch.setattr(draft, "first_message", fake_first_message)
    examples = [
        (
            "Subcategory: Voorraadcontrole\nEmail: made-up",
            json.dumps({"english": "Count the stock"}),
        )
    ]
    out = contestants.model_draft_kind(
        "made-up email",
        "Voorraadcontrole",
        "made-up-model",
        examples=examples,
        hint="count (count the stock)",
    )
    assert out == {"draft": "made-up", "kind": "count"}
    assert seen["kwargs"]["kind_mode"] is True
    assert seen["kwargs"]["hint"] == "count (count the stock)"
    assert seen["kwargs"]["model"] == "made-up-model"
    ((example_in, example_out),) = seen["kwargs"]["examples"]
    assert example_in == examples[0][0]
    assert json.loads(example_out) == {"kind": "count", "english": "Count the stock"}


def test_model_draft_kind_never_crashes(monkeypatch):
    def boom(*args, **kwargs):
        raise RuntimeError("no model")

    monkeypatch.setattr(draft, "first_message", boom)
    r = contestants.model_draft_kind("email", "Surplus", "some-model", examples=[])
    assert r["draft"] is None and r["problems"] == ["ollama error: RuntimeError"]


def test_the_qwen_rows_name_the_default_model():
    assert run_benchmark.MODELS["qwen3-4b"] == run_benchmark.MODELS["qwen3-4b-kind"]
    assert run_benchmark.MODELS["qwen3-4b"] == "hf.co/unsloth/Qwen3-4B-Instruct-2507-GGUF:Q4_K_M"


def test_check_kind_hint_does_nothing_on_import():
    import check_kind_hint  # it reads the 26 Nov run files only when main() runs

    assert callable(check_kind_hint.main)
    assert check_kind_hint.RUN_DIR.name == "real_2026-11-26_kind"


def test_check_kind_hint_help_reads_nothing(monkeypatch, capsys):
    import check_kind_hint

    def no_reading(*args, **kwargs):
        raise AssertionError("--help must stop before it reads folder 11")

    monkeypatch.setattr(check_kind_hint, "load_real", no_reading)
    with pytest.raises(SystemExit) as stop:
        check_kind_hint.main(["--help"])
    assert stop.value.code == 0
    assert "prints counts only" in capsys.readouterr().out


def test_load_real_stops_clearly_on_the_made_up_folder_11(tmp_path, monkeypatch):
    # the columns that ceva-made-up-data writes to folder 11 (draft examples only), made-up values
    made_up = pd.DataFrame(
        {
            "Call Number": ["M0000 0001"],
            "split": ["test"],
            "Subcategory": ["Hermetingsverzoek"],
            "email_body_masked": ["Graag meten."],
            "first_msg": ["Could you re-measure the item?"],
            "first_msg_masked": ["Could you re-measure the item?"],
        }
    )
    path = tmp_path / "first_message_to_colleague.parquet"
    made_up.to_parquet(path)
    monkeypatch.setattr(run_benchmark, "FIRST_MESSAGE_FILE", path)
    with pytest.raises(SystemExit) as stop:
        run_benchmark.load_real(10, 42)
    message = str(stop.value.code)
    assert "no column created, request_type, site, email_body" in message
    assert "--data made_up" in message


# ---------------------------------------------------------------- Qwen3-8B rows and the vLLM backend (decision 0008)
def test_the_qwen3_8b_rows_use_fixed_model_ids():
    from ceva_helper.core import settings

    assert run_benchmark.MODELS["qwen3-8b"] == settings.QWEN3_8B_DRAFT_MODEL
    assert run_benchmark.MODELS["qwen3-8b-vllm"] == "Qwen/Qwen3-8B"
    assert run_benchmark.MODELS["qwen3-8b-awq-vllm"] == "Qwen/Qwen3-8B-AWQ"
    assert run_benchmark.MODELS["ministral-3-14b"] == settings.DEFAULT_DRAFT_MODEL  # not changed


def test_the_benchmark_stops_when_vllm_is_on_another_computer(monkeypatch):
    import urllib.request

    from ceva_helper.core import settings

    monkeypatch.setattr(urllib.request, "_opener", None)  # pytest puts the old opener back
    monkeypatch.setattr(draft, "BACKEND", "vllm")
    monkeypatch.setattr(settings, "DRAFT_BACKEND", "vllm")
    monkeypatch.setattr(settings, "VLLM_URL", "http://10.1.2.3:8000")
    with pytest.raises(
        SystemExit, match="VLLM_URL is http://10.1.2.3:8000, which is not this laptop"
    ):
        run_benchmark.main(["--contestants", "rules"])


def test_the_benchmark_keeps_scoring_meaning_with_bge_m3(tmp_path):
    """Decision 0012 changed the field helper's meaning model; the draft scores were set with bge-m3."""
    out = tmp_path / "out"
    run_benchmark.main(
        [
            "--data",
            str(MADE_UP),
            "--contestants",
            "rules",
            "--out",
            str(out),
            "--results-dir",
            str(tmp_path),
            "--judge-sample",
            "0",
        ],
        draft_fn=fake_draft,
        embed_fn=fake_embed,
        judge_call=fake_judge,
    )
    assert [f.name for f in out.rglob("embeddings_*.npz")] == ["embeddings_bge_m3.npz"]

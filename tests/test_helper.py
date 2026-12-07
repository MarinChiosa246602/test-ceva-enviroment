"""Tests for the helper (core/pipeline.py, fields/field_model.py, core/settings.py).

Only MADE-UP data is used here: made-up emails, made-up lookup tables, made-up supplier names and
made-up history rows with DEMO-... ticket numbers. No CEVA data is read.
"""

import importlib
from pathlib import Path

import joblib
import pandas as pd
import pytest
import sklearn

from ceva_helper.core import pipeline, settings
from ceva_helper.fields import field_model

ROOT = Path(__file__).resolve().parent.parent  # the code folder (the one with pyproject.toml)

T = pd.Timestamp
NOW = T("2026-10-10 09:15")
NAN = float("nan")

# ---------------------------------------------------------------- made-up emails
LVB_EMAIL = (
    "10-10-2026 09:15 PERSON_000:\n"
    "Onderwerp: Partnervraag\n"
    "Type verzoek: Hermetingsverzoek\n"
    "Locatie: BFC2\n"
    "Seller ID: 1234567\n"
    "ITEM000000111 2x\n"
    "Met vriendelijke groet,\n"
    "PERSON_000"
)
OWN_OWNER_EMAIL = (
    "10-10-2026 09:20 PERSON_000:\n"
    "Onderwerp: Input DC\n"
    "Type verzoek: Voorraadcontrole\n"
    "Locatie: BFC1\n"
    "Owner: BOL\n"
    "ITEM000000222"
)
OWN_SUPPLIER_EMAIL = (
    "10-10-2026 09:25 PERSON_000:\n"
    "Onderwerp: Input DC\n"
    "Type verzoek: Inbound vragen\n"
    "Locatie: bfc-xl\n"
    "Leverancier: 54321 (ACME)\n"
)

# ---------------------------------------------------------------- made-up lookups and supplier list
LOOKUPS = {
    "category": {"hermetingsverzoek": "Category X", "voorraadcontrole": "Category Y"},
    "subcategory": {"hermetingsverzoek": "Subcategory X1", "voorraadcontrole": "Subcategory Y1"},
    "site": {"BFC2": "Queue BFC2", "BFCXL": "Queue BFC XL"},
}
SUPPLIERS = pd.DataFrame(
    {"supplier_id": ["1234567-r", "54321"], "supplier_name": ["Demo Seller A", "Demo Supplier B"]}
)

# ---------------------------------------------------------------- made-up product history
HISTORY = pd.DataFrame(
    {
        "Call Number": ["DEMO-A", "DEMO-B", "DEMO-C", "DEMO-D", "DEMO-E", "DEMO-F", "DEMO-NOW"],
        "code": ["ITEM000000111"] * 7,
        "created": [
            T("2026-09-01"),  # answered inside the 60 days
            T("2026-10-05"),  # answered inside the 60 days, the last one
            T("2026-10-08"),  # still open
            T("2026-06-01"),  # answered, but before the 60 days
            T("2026-10-11"),  # made after the new email: ignored
            T("2026-10-09"),  # completed after the new email arrived: still open at that time
            T("2026-10-10 08:00"),  # the ticket itself: ignored
        ],
        "completed": [
            T("2026-09-03"),
            T("2026-10-07"),
            pd.NaT,
            T("2026-06-02"),
            pd.NaT,
            T("2026-10-12"),
            pd.NaT,
        ],
        "Closure Code": ["Code 1", "Code 2", None, "Code 3", None, "Code 4", None],
    }
)
LINES = dict(list(HISTORY.groupby("code")))  # the same shape the app uses: code -> its rows


def parse(email):
    """Run steps 2, 4a and 3 on one email; return parts, form and kind."""
    parts = pipeline.clean_email(email)
    form = pipeline.read_form(parts["body"])
    return parts, form, pipeline.classify(parts, form)


# ================================================================ step 2: clean_email
def test_clean_email_reads_header_and_subject():
    parts = pipeline.clean_email(LVB_EMAIL)
    assert parts["logged"] == "10-10-2026 09:15"
    assert parts["sender"] == "PERSON_000"
    assert parts["subject"] == "Partnervraag"
    assert "Onderwerp" not in parts["body"]


def test_clean_email_reads_english_header_lines():
    email = "Sent: 10-10-2026\nTo: PERSON_9998\nCc: PERSON_9999\nSubject: RE: vraag\nHallo"
    parts = pipeline.clean_email(email)
    assert parts["sent"] == "10-10-2026"
    assert parts["to"] == "PERSON_9998"
    assert parts["cc"] == "PERSON_9999"
    assert parts["subject"] == "RE: vraag"
    assert parts["body"] == "Hallo"


def test_clean_email_without_header_line():
    parts = pipeline.clean_email("Hallo, een vraag over een product.")
    assert parts["logged"] == ""
    assert parts["sender"] == ""
    assert parts["body"] == "Hallo, een vraag over een product."


def test_clean_email_cuts_signature():
    parts = pipeline.clean_email(LVB_EMAIL)
    assert parts["body"] == (
        "Type verzoek: Hermetingsverzoek\nLocatie: BFC2\nSeller ID: 1234567\nITEM000000111 2x"
    )
    english = pipeline.clean_email("Please check.\nKind regards,\nPERSON_003\nMore text")
    assert english["body"] == "Please check."


def test_clean_email_drops_footer_noise_and_extra_blank_lines():
    email = "Regel een\n\n\n\nRegel twee\nwww.bol.com\n[https://example.test/logo.png]\n?"
    parts = pipeline.clean_email(email)
    assert parts["body"] == "Regel een\n\nRegel twee"


def test_clean_email_header_lines_only_at_the_top():
    lines = [f"regel {n}" for n in range(1, 9)] + ["Onderwerp: laat"]
    parts = pipeline.clean_email("\n".join(lines))
    assert parts["subject"] == ""
    assert parts["body"].endswith("Onderwerp: laat")


# ================================================================ step 4a: read_form
def test_read_form_maps_labels_to_fields():
    form = pipeline.read_form("Type verzoek: Hermetingsverzoek\nLocatie: BFC2\nSeller ID: 1234567")
    assert form["type"] == {
        "value": "Hermetingsverzoek",
        "evidence": "Type verzoek: Hermetingsverzoek",
    }
    assert form["location"]["value"] == "BFC2"
    assert form["seller_id"]["value"] == "1234567"


def test_read_form_label_with_stars():
    form = pipeline.read_form("**Type verzoek**: Voorraadcontrole")
    assert form["type"]["value"] == "Voorraadcontrole"


def test_read_form_value_on_the_next_line():
    form = pipeline.read_form("Locatie:\n\nBFC2\nSeller ID: 1234567")
    assert form["location"] == {"value": "BFC2", "evidence": "Locatie: / BFC2"}


def test_read_form_next_line_is_another_label():
    form = pipeline.read_form("Locatie:\nSeller ID: 1234567")
    assert form["location"]["value"] == ""
    assert form["seller_id"]["value"] == "1234567"


def test_read_form_ignores_unknown_label():
    form = pipeline.read_form("Kleur: rood\nLocatie: BFC2")
    assert set(form) == {"location"}


def test_read_form_first_one_wins():
    form = pipeline.read_form("Locatie: BFC2\nWarehouse: BFC1")
    assert form["location"]["value"] == "BFC2"


def test_read_form_evidence_is_cut_at_120_characters():
    long_text = "x" * 200
    form = pipeline.read_form(f"Probleembeschrijving: {long_text}")
    assert form["problem"]["value"] == long_text
    assert len(form["problem"]["evidence"]) == 120


# ================================================================ product_codes
def test_product_codes_keep_order_and_drop_duplicates():
    text = "ITEM000000222 en ITEM000000111, nog eens ITEM000000222"
    assert pipeline.product_codes(text) == ["ITEM000000222", "ITEM000000111"]


def test_product_codes_drop_the_zero_code():
    text = "ITEM000000000 ITEM000000111"
    assert pipeline.product_codes(text, zero_code="ITEM000000000") == ["ITEM000000111"]
    assert pipeline.product_codes(text) == ["ITEM000000000", "ITEM000000111"]


def test_product_codes_need_exactly_nine_digits():
    assert pipeline.product_codes("ITEM0000001112 XITEM000000111 ITEM00000011") == []


# ================================================================ step 3: classify
def test_classify_lvb_template():
    _, _, kind = parse(LVB_EMAIL)
    assert kind == {"kind": "bol template (LVB)", "template": "Hermeting", "stream": "LVB"}


def test_classify_own_by_owner_bol():
    _, form, kind = parse(OWN_OWNER_EMAIL)
    assert pipeline.stream_from_form(form) == ("Own", "rule: Owner is BOL")
    assert kind == {"kind": "bol template (Own)", "template": "Voorraadcontrole", "stream": "Own"}


def test_classify_own_by_leverancier():
    _, form, kind = parse(OWN_SUPPLIER_EMAIL)
    assert pipeline.stream_from_form(form) == ("Own", "rule: Leverancier / Supplier ID line")
    assert kind["stream"] == "Own"
    assert kind["template"] == "Inbound vragen"


def test_classify_type_with_dot_and_star():
    email = "10-10-2026 09:15 PERSON_000:\nType verzoek: Hermetingsverzoek.*\nSeller ID: 1234567"
    _, _, kind = parse(email)
    assert kind["template"] == "Hermeting"


def test_classify_type_not_in_the_guideline_for_this_stream():
    email = "10-10-2026 09:15 PERSON_000:\nType verzoek: Hermeting\nOwner: BOL"
    _, _, kind = parse(email)
    assert kind == {
        "kind": "bol template, type not in the guideline",
        "template": None,
        "stream": "Own",
        "unknown_type": "Hermeting",
    }


def test_classify_unknown_type():
    email = "10-10-2026 09:15 PERSON_000:\nType verzoek: Iets nieuws\nSeller ID: 1234567"
    _, _, kind = parse(email)
    assert kind["kind"] == "bol template, type not in the guideline"
    assert kind["unknown_type"] == "Iets nieuws"
    assert kind["stream"] == "LVB"


def test_classify_dhl():
    _, _, kind = parse("10-10-2026 09:15 DHL Parcel NL:\nZending vertraagd.")
    assert kind == {"kind": "Carrier message (DHL)", "template": None, "stream": None}


def test_classify_mailbox():
    _, _, kind = parse("10-10-2026 09:15 BFC2 Inbound:\nOnderwerp: Overzicht\nZie bijlage.")
    assert kind["kind"] == "Warehouse or system mailbox"


def test_classify_reply():
    _, _, kind = parse("10-10-2026 09:15 PERSON_000:\nOnderwerp: RE: Partnervraag\nDank je.")
    assert kind["kind"] == "Reply or forward"


def test_classify_input_dc_without_type_line():
    _, _, kind = parse("10-10-2026 09:15 PERSON_000:\nOnderwerp: Input DC\nGraag checken.")
    assert kind["kind"] == "bol request without type line"


def test_classify_free_text():
    _, _, kind = parse("10-10-2026 09:15 NAME_9999:\nOnderwerp: Vraag\nKunnen jullie dit checken?")
    assert kind == {"kind": "Free text request", "template": None, "stream": None}


# ================================================================ step 4b: propose_fields
def test_norm_location():
    assert pipeline.norm_location("BFC XL") == "BFCXL"
    assert pipeline.norm_location("bfc-xl") == "BFCXL"
    assert pipeline.norm_location("BFCXL") == "BFCXL"
    assert pipeline.norm_location(" BFC 2 ") == "BFC2"
    assert pipeline.norm_location(None) == ""


def test_propose_fields_lvb():
    _, form, kind = parse(LVB_EMAIL)
    props = pipeline.propose_fields(form, kind, LOOKUPS)
    assert props["Category"] == (
        "Category X",
        "rule: Type verzoek -> most common Category",
        "Type verzoek: Hermetingsverzoek",
    )
    assert props["Subcategory"][0] == "Subcategory X1"
    # BFC2 is in CEVA's warehouse list (compound 'BFC 2'), which comes before the learned sites
    assert props["Operator Group"] == (
        "BFC 2",
        "rule: Locatie -> CEVA warehouse list",
        "Locatie: BFC2",
    )
    assert props["Call Type"] == ("LVB", "rule: Seller ID line", "Seller ID: 1234567")
    assert props["Supplier"] == ("1234567-r", "rule: Seller ID + '-r'", "Seller ID: 1234567")


def test_propose_fields_lvb_takes_the_first_number():
    _, form, kind = parse("10-10-2026 09:15 PERSON_000:\nSeller ID: nr 12 / 7654321 en 1234567")
    props = pipeline.propose_fields(form, kind, LOOKUPS)
    assert props["Supplier"][0] == "7654321-r"


def test_propose_fields_lvb_seller_without_number():
    _, form, kind = parse("10-10-2026 09:15 PERSON_000:\nSeller ID: onbekend")
    props = pipeline.propose_fields(form, kind, LOOKUPS)
    assert props["Call Type"][0] == "LVB"
    assert "Supplier" not in props


def test_propose_fields_own_supplier_and_site_spelling():
    _, form, kind = parse(OWN_SUPPLIER_EMAIL)
    props = pipeline.propose_fields(form, kind, LOOKUPS)
    assert props["Operator Group"][0] == "BFC XL"  # 'bfc-xl': compound 'BFC XL' of CEVA's list
    assert props["Call Type"] == (
        "Own",
        "rule: Leverancier / Supplier ID line",
        "Leverancier: 54321 (ACME)",
    )
    assert props["Supplier"] == ("54321", "rule: Leverancier number", "Leverancier: 54321 (ACME)")
    assert "Category" not in props  # 'inbound vragen' is not in the made-up lookup


def test_propose_fields_unknown_type_and_site():
    email = "10-10-2026 09:15 PERSON_000:\nType verzoek: Surplus\nLocatie: BFC9\nSeller ID: 7654321"
    _, form, kind = parse(email)
    props = pipeline.propose_fields(form, kind, LOOKUPS)
    assert set(props) == {"Call Type", "Supplier"}


# ================================================================ step 4c: check_supplier
def test_check_supplier():
    _, form, kind = parse(LVB_EMAIL)
    props = pipeline.propose_fields(form, kind, LOOKUPS)
    assert pipeline.check_supplier(form, props, SUPPLIERS) == {
        "status": "known",
        "supplier_id": "1234567-r",
        "supplier_name": "Demo Seller A",
    }
    assert pipeline.check_supplier(form, props, None) is None
    unknown = {"Supplier": ("7654321-r", "rule", "line")}
    assert pipeline.check_supplier(form, unknown, SUPPLIERS)["status"] == (
        "not in the supplier list, please check"
    )


def test_check_supplier_by_name():
    _, form, kind = parse("10-10-2026 09:15 PERSON_000:\nLeverancier: Demo Supplier B")
    props = pipeline.propose_fields(form, kind, LOOKUPS)
    assert "Supplier" not in props
    assert pipeline.check_supplier(form, props, SUPPLIERS) == {
        "status": "found by name",
        "supplier_id": "54321",
        "supplier_name": "Demo Supplier B",
    }


# ================================================================ step 5: template_check
def test_template_check_complete():
    parts, form, kind = parse(LVB_EMAIL)
    result = pipeline.template_check(kind, form, pipeline.product_codes(parts["body"]))
    assert result["template"] == "LVB - Hermeting"
    assert [c["field"] for c in result["checks"]] == ["type", "location", "seller_id", "products"]
    assert all(c["level"] == "advice" for c in result["checks"])
    assert result["complete"] is True


def test_template_check_missing_products():
    email = LVB_EMAIL.replace("ITEM000000111 2x\n", "")
    parts, form, kind = parse(email)
    result = pipeline.template_check(kind, form, pipeline.product_codes(parts["body"]))
    assert result["complete"] is False
    assert [c["field"] for c in result["checks"] if not c["present"]] == ["products"]


def test_template_check_missing_problem_for_own():
    parts, form, kind = parse(OWN_OWNER_EMAIL)
    result = pipeline.template_check(kind, form, pipeline.product_codes(parts["body"]))
    assert result["template"] == "Own - Voorraadcontrole"
    assert [c["field"] for c in result["checks"] if not c["present"]] == ["problem"]


def test_template_check_without_template():
    kind = {"kind": "Free text request", "template": None, "stream": None}
    assert pipeline.template_check(kind, {}, []) == {
        "template": None,
        "checks": [],
        "complete": None,
    }


# ================================================================ step 6: history_for
def test_history_window_is_60_days():
    assert pipeline.WINDOW_DAYS == 60


def test_history_answered_in_the_window():
    (row,) = pipeline.history_for(["ITEM000000111"], "DEMO-NOW", NOW, LINES)
    assert row["position"] == 1
    assert row["code"] == "ITEM000000111"
    assert row["answered"] == 2  # DEMO-A and DEMO-B; DEMO-D is older than 60 days
    assert row["last_call"] == "DEMO-B"
    assert row["last_date"] == T("2026-10-07")
    assert row["last_closure"] == "Code 2"


def test_history_still_open():
    (row,) = pipeline.history_for(["ITEM000000111"], "DEMO-NOW", NOW, LINES)
    assert row["open_calls"] == ["DEMO-C", "DEMO-F"]


def test_history_ignores_future_ticket():
    (row,) = pipeline.history_for(["ITEM000000111"], "DEMO-NOW", NOW, LINES)
    assert "DEMO-E" not in row["open_calls"]
    assert row["last_call"] != "DEMO-E"


def test_history_ignores_own_ticket():
    (row,) = pipeline.history_for(["ITEM000000111"], "DEMO-NOW", NOW, LINES)
    assert "DEMO-NOW" not in row["open_calls"]
    (other,) = pipeline.history_for(["ITEM000000111"], "DEMO-OTHER", NOW, LINES)
    assert "DEMO-NOW" in other["open_calls"]


def test_history_shorter_window():
    (row,) = pipeline.history_for(["ITEM000000111"], "DEMO-NOW", NOW, LINES, window_days=30)
    assert row["answered"] == 1


def test_history_unknown_product():
    rows = pipeline.history_for(["ITEM000000111", "ITEM000000999"], "DEMO-NOW", NOW, LINES)
    assert rows[1] == {
        "position": 2,
        "code": "ITEM000000999",
        "answered": 0,
        "last_call": None,
        "last_date": None,
        "last_closure": None,
        "open_calls": [],
    }


# ================================================================ run(): all steps at once
def test_run_without_model():
    ticket = pd.Series({"Call Number": "DEMO-NOW", "request": LVB_EMAIL, "created": NOW})
    result = pipeline.run(ticket, LOOKUPS, LINES, zero_code=None, supplier_list=SUPPLIERS)
    assert set(result) == {
        "parts",
        "form",
        "codes",
        "kind",
        "proposals",
        "choices",
        "model",
        "supplier",
        "check",
        "history",
    }
    assert result["codes"] == ["ITEM000000111"]
    assert result["kind"]["kind"] == "bol template (LVB)"
    assert result["proposals"]["Category"][0] == "Category X"
    assert result["choices"] == {}
    assert result["model"] is None
    assert result["supplier"]["status"] == "known"
    assert result["check"]["complete"] is True
    assert result["history"][0]["answered"] == 2


class AgreeingModel(field_model.FieldModel):
    """A stand-in for a trained model: always guesses Category X / Subcategory X1."""

    def guess_many(self, parts_list, forms_list, index=None):
        """Return one made-up guess row per email."""
        n = len(parts_list)
        return pd.DataFrame(
            {
                "best_cat": ["Category X"] * n,
                "best_sub": ["Subcategory X1"] * n,
                "conf_cat": [0.99] * n,
                "conf_sub": [0.98] * n,
                "fill_cat": ["Category X"] * n,
                "fill_sub": ["Subcategory X1"] * n,
            }
        )


def test_run_with_a_model_that_agrees():
    ticket = pd.Series({"Call Number": "DEMO-NOW", "request": LVB_EMAIL, "created": NOW})
    result = pipeline.run(ticket, LOOKUPS, LINES, zero_code=None, field_model=AgreeingModel({}))
    assert result["proposals"]["Category"] == (
        "Category X",
        "rule: Type verzoek -> most common Category; model agrees (99% sure)",
        "Type verzoek: Hermetingsverzoek",
    )
    assert result["proposals"]["Subcategory"][1].endswith("; model agrees")
    assert result["choices"] == {}
    assert result["model"]["best_cat"] == "Category X"


# ================================================================ field_model: B, rule and model check each other
RULE_SOURCE_CAT = "rule: Type verzoek -> most common Category"
RULE_SOURCE_SUB = "rule: Type verzoek -> most common Subcategory"
EVIDENCE = "Type verzoek: Hermetingsverzoek"
MODEL_EVIDENCE = "the words of the whole email"


def rule_props(cat="Cat A", sub="Sub A1"):
    """Made-up rule proposals, as propose_fields() gives them."""
    props = {"Call Type": ("LVB", "rule: Seller ID line", "Seller ID: 1234567")}
    if cat is not None:
        props["Category"] = (cat, RULE_SOURCE_CAT, EVIDENCE)
    if sub is not None:
        props["Subcategory"] = (sub, RULE_SOURCE_SUB, EVIDENCE)
    return props


def guess(best_cat, best_sub, fill_cat=NAN, fill_sub=NAN, conf_cat=0.99, conf_sub=0.98):
    """One made-up row of FieldModel.guess_many (NaN where the model fills nothing)."""
    return {
        "best_cat": best_cat,
        "best_sub": best_sub,
        "conf_cat": conf_cat,
        "conf_sub": conf_sub,
        "fill_cat": fill_cat,
        "fill_sub": fill_sub,
    }


def test_check_each_other_agree():
    props, choices = field_model.check_each_other(rule_props(), guess(" cat a", "SUB A1 "))
    assert props["Category"] == (
        "Cat A",
        f"{RULE_SOURCE_CAT}; model agrees (99% sure)",
        EVIDENCE,
    )
    assert props["Subcategory"] == ("Sub A1", f"{RULE_SOURCE_SUB}; model agrees", EVIDENCE)
    assert props["Call Type"][0] == "LVB"
    assert choices == {}


def test_check_each_other_does_not_change_the_input():
    original = rule_props()
    field_model.check_each_other(original, guess("Cat B", "Sub B1"))
    assert original == rule_props()


def test_check_each_other_disagree_on_category_gives_two_choices():
    props, choices = field_model.check_each_other(rule_props(), guess("Cat B", "Sub B1"))
    assert "Category" not in props
    assert "Subcategory" not in props
    assert props["Call Type"][0] == "LVB"
    assert choices == {
        "Category": ["Cat A", "Cat B"],
        "Subcategory": ["Sub A1", "Sub B1"],
        "pairs": [("our rule", "Cat A", "Sub A1"), ("the model", "Cat B", "Sub B1")],
    }


def test_check_each_other_disagree_same_subcategory_name_once():
    _, choices = field_model.check_each_other(rule_props(sub="Sub X"), guess("Cat B", "Sub X"))
    assert choices["Subcategory"] == ["Sub X"]


def test_check_each_other_disagree_on_subcategory_only():
    props, choices = field_model.check_each_other(rule_props(), guess("Cat A", "Sub A2"))
    assert props["Category"][0] == "Cat A"
    assert "Subcategory" not in props
    assert choices == {"Subcategory": ["Sub A1", "Sub A2"]}


def test_check_each_other_no_rule_model_only_when_filled():
    props, choices = field_model.check_each_other(
        rule_props(cat=None, sub=None),
        guess("Cat B", "Sub B1", fill_cat="Cat B", fill_sub="Sub B1"),
    )
    assert props["Category"] == ("Cat B", "model (99% sure)", MODEL_EVIDENCE)
    assert props["Subcategory"] == ("Sub B1", "model (98% sure)", MODEL_EVIDENCE)
    assert choices == {}


def test_check_each_other_no_rule_model_not_sure():
    props, choices = field_model.check_each_other(
        rule_props(cat=None, sub=None), guess("Cat B", "Sub B1")
    )
    assert "Category" not in props
    assert "Subcategory" not in props
    assert choices == {}


def test_check_each_other_no_rule_model_sure_of_category_only():
    props, _ = field_model.check_each_other(
        rule_props(cat=None, sub=None), guess("Cat B", "Sub B1", fill_cat="Cat B")
    )
    assert props["Category"][0] == "Cat B"
    assert "Subcategory" not in props


def test_check_each_other_no_rule_category_drops_rule_subcategory():
    props, _ = field_model.check_each_other(rule_props(cat=None), guess("Cat B", "Sub B1"))
    assert "Subcategory" not in props


def test_check_each_other_rule_without_subcategory_takes_model_subcategory():
    props, choices = field_model.check_each_other(
        rule_props(sub=None), guess("Cat A", "Sub A3", fill_cat="Cat A", fill_sub="Sub A3")
    )
    assert props["Category"][0] == "Cat A"
    assert props["Subcategory"] == (
        "Sub A3",
        "model (98% sure), under the agreed Category",
        MODEL_EVIDENCE,
    )
    assert choices == {}


def test_check_each_other_rule_without_subcategory_model_not_sure():
    props, _ = field_model.check_each_other(rule_props(sub=None), guess("Cat A", "Sub A3"))
    assert props["Category"][0] == "Cat A"
    assert "Subcategory" not in props


def test_check_each_other_model_without_subcategory_guess_gives_single_choice():
    props, choices = field_model.check_each_other(rule_props(), guess("Cat A", NAN))
    assert "Subcategory" not in props
    assert choices == {"Subcategory": ["Sub A1"]}


# ================================================================ field_model: our words and loading
def test_slug():
    assert field_model.slug("Missende items/zending") == "missende_items_zending"
    assert field_model.slug("") == "none"


def test_our_words():
    parts, form, _ = parse(LVB_EMAIL)
    assert field_model.our_words(parts, form) == (
        "our_type_hermetingsverzoek our_tpl_hermeting our_stream_lvb "
        "our_kind_bol_template_lvb our_loc_bfc2"
    )


def test_features_end_with_our_words():
    parts, form, _ = parse(LVB_EMAIL)
    feat = field_model.features([parts], [form])
    assert len(feat) == 1
    assert feat.iloc[0].endswith(" " + field_model.our_words(parts, form))


def test_load_without_a_model_file(tmp_path):
    model, reason = field_model.FieldModel.load(tmp_path / "field_model.joblib")
    assert model is None
    assert reason == "no model yet: run ceva-train"


def test_load_a_broken_model_file(tmp_path):
    path = tmp_path / "field_model.joblib"
    path.write_bytes(b"not a model")
    model, reason = field_model.FieldModel.load(path)
    assert model is None
    assert "could not be read" in reason


def test_load_checks_versions(tmp_path):
    path = tmp_path / "field_model.joblib"
    joblib.dump({"sklearn_version": "0.0", "test_start": "2026-07-01"}, path)
    model, reason = field_model.FieldModel.load(path)
    assert model is None
    assert "scikit-learn 0.0" in reason

    joblib.dump({"sklearn_version": sklearn.__version__, "test_start": "2026-07-01"}, path)
    model, reason = field_model.FieldModel.load(path, test_start="2026-08-01")
    assert model is None
    assert "another test start" in reason

    model, reason = field_model.FieldModel.load(path, test_start="2026-07-01")
    assert isinstance(model, field_model.FieldModel)
    assert reason == ""


# ================================================================ settings
def test_settings_defaults(monkeypatch):
    monkeypatch.delenv("CEVA_DATA_DIR", raising=False)
    monkeypatch.delenv("OLLAMA_URL", raising=False)
    importlib.reload(settings)
    assert settings.DATA_DIR.name == "data"
    assert settings.DATA_DIR.parent == ROOT
    assert settings.SIM_DIR == settings.DATA_DIR / "10 Simulated TOPdesk (Plan B)"
    assert settings.OLLAMA_URL == "http://127.0.0.1:11434"


def test_settings_from_environment(monkeypatch, tmp_path):
    monkeypatch.setenv("CEVA_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("OLLAMA_URL", "http://127.0.0.1:9999")
    try:
        importlib.reload(settings)
        assert tmp_path == settings.DATA_DIR
        assert settings.FIRST_MESSAGE_FILE.parent.parent == tmp_path
        assert settings.OLLAMA_URL == "http://127.0.0.1:9999"
    finally:
        monkeypatch.delenv("CEVA_DATA_DIR")
        monkeypatch.delenv("OLLAMA_URL")
        importlib.reload(settings)  # back to the defaults for the other tests


@pytest.mark.parametrize("label", ["locatie", "warehouse", "location", "site"])
def test_location_label_spellings(label):
    assert pipeline.LABEL_TO_FIELD[label] == "location"

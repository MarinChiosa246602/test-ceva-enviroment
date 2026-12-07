"""Tests of the meaning model and the ensemble (fields/ensemble.py, fields/field_model.py).

Made-up data only. No Ollama: the embedding step is replaced by a small deterministic function.
"""

import hashlib

import numpy as np
import pandas as pd
import pytest

from ceva_helper.core import pipeline
from ceva_helper.fields import ensemble as ens
from ceva_helper.fields import field_model


# ================================================================ the text that is embedded
def test_embed_text_subject_body_and_words():
    parts = {"subject": "Retour kwijt", "body": "Type verzoek: Retour\nHet pakket is weg."}
    assert ens.embed_text(parts) == "Retour kwijt\nType verzoek: Retour\nHet pakket is weg."
    assert ens.embed_text(parts, "our_type_retour our_loc_bfc2").endswith(
        "weg.\nour_type_retour our_loc_bfc2"
    )


def test_embed_text_cuts_a_long_body_before_adding_the_words():
    parts = {"subject": "S", "body": "x" * 5000}
    text = ens.embed_text(parts, "our_type_none")
    assert len(text) == ens.MAX_CHARS + len("\nour_type_none")


def test_embed_text_empty_email():
    assert ens.embed_text({"subject": "", "body": "  \n "}) == ens.EMPTY
    assert ens.embed_text({"subject": None, "body": None}, "w") == f"{ens.EMPTY}\nw"


# ================================================================ the vector cache (no Ollama)
def fake_embed(texts):
    """A deterministic 3-number 'embedding' of a text, so tests need no Ollama."""
    return np.array(
        [
            [len(t), sum(map(ord, t)) % 97, int(hashlib.sha256(t.encode()).hexdigest()[:2], 16)]
            for t in texts
        ],
        dtype=np.float32,
    )


class Counting:
    """Wraps fake_embed and counts how many texts were embedded."""

    def __init__(self):
        """Start with nothing embedded."""
        self.texts = []

    def __call__(self, texts):
        """Embed like fake_embed and remember the texts."""
        self.texts.extend(texts)
        return fake_embed(texts)


def test_cache_embeds_once_then_reads_from_disk(tmp_path):
    keys, texts = ["M1", "M2", "M3"], ["een", "twee", "drie"]
    counter = Counting()
    first = ens.VectorCache(tmp_path / "v.npz", "fake").get(keys, texts, embed_fn=counter)
    assert len(counter.texts) == 3
    again = ens.VectorCache(tmp_path / "v.npz", "fake").get(keys, texts, embed_fn=counter)
    assert len(counter.texts) == 3  # nothing embedded the second time
    assert np.array_equal(first, again)
    assert np.array_equal(first, fake_embed(texts))


def test_cache_reembeds_only_the_changed_text(tmp_path):
    keys, texts = ["M1", "M2", "M3"], ["een", "twee", "drie"]
    ens.VectorCache(tmp_path / "v.npz", "fake").get(keys, texts, embed_fn=fake_embed)
    counter = Counting()
    out = ens.VectorCache(tmp_path / "v.npz", "fake").get(
        keys, ["een", "TWEE anders", "drie"], embed_fn=counter
    )
    assert counter.texts == ["TWEE anders"]
    assert np.array_equal(out[1], fake_embed(["TWEE anders"])[0])


def test_cache_returns_rows_in_the_order_asked(tmp_path):
    cache = ens.VectorCache(tmp_path / "v.npz", "fake")
    cache.get(["M1", "M2", "M3"], ["een", "twee", "drie"], embed_fn=fake_embed)
    out = cache.get(["M3", "M1"], ["drie", "een"], embed_fn=fake_embed)
    assert np.array_equal(out, fake_embed(["drie", "een"]))


def test_cache_is_per_model(tmp_path):
    ens.VectorCache(tmp_path / "v.npz", "model-a").get(["M1"], ["een"], embed_fn=fake_embed)
    before = (tmp_path / "v.npz").read_bytes()
    counter = Counting()
    other = ens.VectorCache(tmp_path / "v.npz", "model-b")
    assert not other.vectors  # another model never uses these vectors
    with pytest.raises(ValueError, match="never overwrite"):  # and never overwrites the file
        other.get(["M1"], ["een"], embed_fn=counter)
    assert counter.texts == [] and (tmp_path / "v.npz").read_bytes() == before


def test_cache_takes_over_the_older_dataset_cache(tmp_path):
    keys, texts = ["M1", "M2"], ["een", "twee"]
    old_vectors = np.array([[1.0, 2.0], [3.0, 4.0]], dtype=np.float32)
    np.savez(
        tmp_path / "v.npz",
        vectors=old_vectors,
        key=hashlib.sha256("|".join(keys).encode()).hexdigest(),
        model="fake",
    )

    def must_not_be_called(texts):
        raise AssertionError("the old cache should have been taken over")

    out = ens.VectorCache(tmp_path / "v.npz", "fake").get(keys, texts, embed_fn=must_not_be_called)
    assert np.array_equal(out, old_vectors)
    with np.load(tmp_path / "v.npz", allow_pickle=False) as z:  # rewritten in the per-ticket shape
        assert "hashes" in z.files


def test_cache_old_file_for_other_tickets_is_not_taken_over(tmp_path):
    np.savez(
        tmp_path / "v.npz",
        vectors=np.zeros((2, 2), np.float32),
        key=hashlib.sha256(b"X|Y").hexdigest(),
        model="fake",
    )
    counter = Counting()
    ens.VectorCache(tmp_path / "v.npz", "fake").get(["M1", "M2"], ["een", "twee"], embed_fn=counter)
    assert len(counter.texts) == 2


def test_cache_checkpoints_and_batches(tmp_path):
    counter = Counting()
    cache = ens.VectorCache(tmp_path / "v.npz", "fake")
    out = cache.get(
        ["M1", "M2", "M3"], ["een", "twee", "drie"], embed_fn=counter, batch=2, checkpoint_every=1
    )
    assert out.shape == (3, 3)
    assert (tmp_path / "v.npz").exists()
    assert not (tmp_path / "v.tmp.npz").exists()


def test_cache_refuses_mismatched_lengths(tmp_path):
    with pytest.raises(ValueError):
        ens.VectorCache(tmp_path / "v.npz", "fake").get(
            ["M1"], ["een", "twee"], embed_fn=fake_embed
        )


# ================================================================ the ensemble: averaging the chances
class FakeWordsModel:
    """Looks like the words model's pipeline (has .steps): reads texts, returns fixed chances."""

    steps = ()

    def __init__(self, classes, proba):
        """Fixed classes and one row of chances."""
        self.classes_ = np.array(classes)
        self._p = np.array(proba, dtype=float)

    def predict_proba(self, texts):
        """The same chances for every text."""
        return np.tile(self._p, (len(texts), 1))


class FakeMeaningModel:
    """Reads vectors, returns fixed chances."""

    def __init__(self, classes, proba):
        """Fixed classes and one row of chances."""
        self.classes_ = np.array(classes)
        self._p = np.array(proba, dtype=float)

    def predict_proba(self, vectors):
        """The same chances for every vector."""
        return np.tile(self._p, (len(vectors), 1))


def test_predict_ensemble_averages_category_and_multiplies_subcategory():
    rows = pd.DataFrame({"feat": ["a", "b"]}, index=[10, 11])
    vectors = np.zeros((2, 3), np.float32)
    cat_w = FakeWordsModel(["Cat A", "Cat B"], [0.6, 0.4])
    cat_e = FakeMeaningModel(["Cat A", "Cat B"], [0.8, 0.2])
    subs_w = {"Cat A": FakeWordsModel(["Sub A1", "Sub A2"], [0.9, 0.1])}
    subs_e = {"Cat A": FakeMeaningModel(["Sub A1", "Sub A2"], [0.5, 0.5])}
    out = ens.predict_ensemble(rows, vectors, cat_w, subs_w, cat_e, subs_e)
    assert list(out.index) == [10, 11]
    assert (out["pred_category"] == "Cat A").all()
    assert out["conf_category"].round(3).tolist() == [0.7, 0.7]  # (0.6 + 0.8) / 2
    assert (out["pred_subcategory"] == "Sub A1").all()
    assert out["conf_subcategory"].round(3).tolist() == [0.49, 0.49]  # 0.7 x 0.7


def test_predict_ensemble_with_different_class_sets_and_a_constant_subcategory():
    rows = pd.DataFrame({"feat": ["a"]})
    vectors = np.zeros((1, 3), np.float32)
    cat_w = FakeWordsModel(["Cat A", "Cat B"], [0.2, 0.8])
    cat_e = FakeMeaningModel(["Cat A", "Cat B", "Cat C"], [0.1, 0.1, 0.8])  # knows one class more
    subs_w = {"Cat B": FakeWordsModel(["Sub B1", "Sub B2"], [0.3, 0.7])}
    subs_e = {"Cat B": ("const", "Sub B1")}  # only one subcategory learned: a 1.0 column
    out = ens.predict_ensemble(rows, vectors, cat_w, subs_w, cat_e, subs_e)
    assert out.loc[0, "pred_category"] == "Cat B"  # (0.8 + 0.1) / 2 = 0.45 beats Cat C at 0.4
    assert round(out.loc[0, "conf_category"], 3) == 0.45
    assert out.loc[0, "pred_subcategory"] == "Sub B1"  # (0.3 + 1.0) / 2 = 0.65 beats 0.35
    assert round(out.loc[0, "conf_subcategory"], 4) == round(0.65 * 0.45, 4)


def test_fit_and_predict_vectors_on_made_up_vectors():
    rng = np.random.default_rng(0)
    cats = ["Cat A", "Cat B", "Cat C"]
    rows, vectors = [], []
    for c, center in zip(cats, [(5, 0, 0), (0, 5, 0), (0, 0, 5)], strict=True):
        for k in range(12):
            rows.append((c, f"{c} sub {k % 2}"))
            vectors.append(np.array(center, dtype=float) + rng.normal(0, 0.3, 3) + (k % 2) * 0.8)
    df = pd.DataFrame(rows, columns=["Category", "Subcategory"], index=range(100, 136))
    vectors = np.array(vectors, dtype=np.float32)
    cat_model, sub_models = ens.fit_vectors(vectors, df, min_sub_train=2)
    pred = ens.predict_vectors(vectors, df.index, cat_model, sub_models)
    assert (pred["pred_category"] == df["Category"]).mean() > 0.9
    assert (pred["conf_subcategory"] <= pred["conf_category"] + 1e-9).all()
    assert set(sub_models) == set(cats)


# ================================================================ FieldModel with the meaning model
EMAILS = [
    "Van: PERSON_1\nOnderwerp: Retour\n\nType verzoek: Retour\nLocatie: BFC2\nSeller ID: 100001\nHet pakket is retour gestuurd.\n",
    "Van: PERSON_2\nOnderwerp: Voorraad\n\nType verzoek: Voorraadcontrole\nLocatie: BFC1\nOwner: BOL\nDe voorraad klopt niet.\n",
]


def parts_and_forms():
    parts = [pipeline.clean_email(e) for e in EMAILS]
    forms = [pipeline.read_form(p["body"]) for p in parts]
    return parts, forms


def words_bundle():
    return {
        "cat": FakeWordsModel(["Cat A", "Cat B"], [0.6, 0.4]),
        "sub": {"Cat A": FakeWordsModel(["Sub A1", "Sub A2"], [0.9, 0.1])},
        "t_cat": 0.5,
        "t_sub": 0.5,
        "manual": set(),
    }


def full_bundle():
    b = words_bundle()
    b["embed"] = {
        "model": "fake",
        "cat": FakeMeaningModel(["Cat A", "Cat B"], [0.8, 0.2]),
        "sub": {"Cat A": FakeMeaningModel(["Sub A1", "Sub A2"], [0.5, 0.5])},
        "t_cat": 0.65,
        "t_sub": 0.4,
        "manual": set(),
    }
    return b


def test_field_model_words_only_bundle():
    fm = field_model.FieldModel(words_bundle())
    assert not fm.has_meaning
    assert "B with C" in fm.describe()
    g = fm.guess_many(*parts_and_forms())
    assert g["best_cat"].tolist() == ["Cat A", "Cat A"]
    assert g["conf_cat"].round(3).tolist() == [0.6, 0.6]
    assert g["fill_cat"].tolist() == ["Cat A", "Cat A"]  # 0.6 >= words line 0.5


def test_field_model_uses_the_ensemble_with_given_vectors():
    fm = field_model.FieldModel(full_bundle())
    assert fm.has_meaning
    assert "meaning model (fake)" in fm.describe()
    parts, forms = parts_and_forms()
    g = fm.guess_many(parts, forms, index=[7, 8], vectors=np.zeros((2, 3), np.float32))
    assert list(g.index) == [7, 8]
    assert g["conf_cat"].round(3).tolist() == [0.7, 0.7]  # the average, not 0.6
    assert g["fill_cat"].tolist() == ["Cat A", "Cat A"]  # 0.7 >= ensemble line 0.65
    assert g["conf_sub"].round(3).tolist() == [0.49, 0.49]
    assert g["fill_sub"].tolist() == ["Sub A1", "Sub A1"]  # 0.49 >= 0.4
    assert fm.note == ""


def test_field_model_embeds_through_embed_fn_when_no_vectors_are_given():
    seen = []

    def embed_fn(texts):
        seen.extend(texts)
        return np.zeros((len(texts), 3), np.float32)

    fm = field_model.FieldModel(full_bundle(), embed_fn=embed_fn)
    parts, forms = parts_and_forms()
    g = fm.guess_many(parts, forms)
    assert len(seen) == 2
    assert seen[0].startswith("Retour\n")  # the subject first ...
    assert "Type verzoek: Retour" in seen[0]  # ... then the body ...
    assert "our_type_retour" in seen[0] and "our_stream_lvb" in seen[0]  # ... and our five words
    assert g["conf_cat"].round(3).tolist() == [0.7, 0.7]


def test_field_model_falls_back_to_the_words_model_when_ollama_is_down():
    def embed_fn(texts):
        raise ConnectionRefusedError("no Ollama")

    fm = field_model.FieldModel(full_bundle(), embed_fn=embed_fn)
    g = fm.guess_many(*parts_and_forms())
    assert g["conf_cat"].round(3).tolist() == [0.6, 0.6]  # the words model alone
    assert g["fill_cat"].tolist() == ["Cat A", "Cat A"]  # with the words model's own line (0.5)
    assert "not reachable" in fm.note and "ConnectionRefusedError" in fm.note


def test_field_model_apply_goes_through_check_each_other():
    fm = field_model.FieldModel(full_bundle(), embed_fn=lambda t: np.zeros((len(t), 3), np.float32))
    parts, forms = parts_and_forms()
    props = {"Category": ("Cat A", "rule", "Type verzoek: Retour")}
    new, choices, g = fm.apply(props, parts[0], forms[0])
    assert new["Category"][0] == "Cat A"
    assert "model agrees (70% sure)" in new["Category"][1]
    assert new["Subcategory"][0] == "Sub A1"  # the model's, under the agreed Category
    assert choices == {}
    assert round(g["conf_cat"], 3) == 0.7

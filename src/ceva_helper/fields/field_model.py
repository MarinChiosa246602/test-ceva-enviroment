"""Step 4b+: Category and Subcategory from the models, checked against our rules ("B"), with our words ("C").

Three sources decide the Category and the Subcategory:
  our rule        the "Type verzoek" line looked up in a table learned from old tickets (pipeline.propose_fields)
  the words model the words toolkit (words_toolkit.py): TF-IDF word scores + calibrated
                  logistic regression, one model for the Category and one per Category for the Subcategory
  the meaning model (ensemble.py): an embedding model (Qwen3-Embedding, bge-m3 before decision 0012) turns the email into numbers, the same logistic regression is
                  learned on them. Added by ceva-train; the helper also runs without it.
The two models vote together: their calibrated chances are averaged (the ensemble), and a value is filled only
above a line that gave at least 97% right on the validation tickets. Then:
  C  both models also read what OUR engine found in the email, as extra words (type, template, LVB or Own,
     kind of email, site). Never a label, so nothing can cheat.
  B  our rule and the models check each other: our rule is kept only when the models' best guess agrees; when
     they disagree, nothing is filled in and the agent gets the two as choices; without a rule, the models' own
     value is used when they are sure enough. Never a Subcategory next to a Category it does not belong to.
Without the meaning model in the saved bundle, or when Ollama is not reachable, the words model works alone.
The trained bundle is learned from ticket text, so it is saved next to the data (git-ignored), never in the code folder.
"""

import re
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import sklearn

from ceva_helper.core.pipeline import classify, norm_location
from ceva_helper.fields import ensemble as ens
from ceva_helper.fields import words_toolkit as toolkit  # the toolkit's code, unchanged

CAT, SUB = "Category", "Subcategory"


# ---------------------------------------------------------------- C: our engine's results as extra words
def slug(x):
    """Turn a value into one lowercase word (letters, digits, underscores); empty becomes 'none'."""
    return re.sub(r"[^a-z0-9]+", "_", str(x).lower()).strip("_") or "none"


def our_words(parts, form):
    """Only what our engine reads from the email itself (never a label), as five words the models can learn from.

    our_type_<the text after "Type verzoek:">   our_tpl_<the template our registry recognised>
    our_stream_<lvb or own>   our_kind_<form, free text, reply, ...>   our_loc_<the site from the Locatie line>
    Missing values become "none" (for example our_type_none when the email has no Type line).
    """
    kind = classify(parts, form)
    loc = norm_location(form.get("location", {}).get("value", ""))
    return " ".join(
        [
            f"our_type_{slug(form.get('type', {}).get('value') or 'none')}",
            f"our_tpl_{slug(kind.get('template') or 'none')}",
            f"our_stream_{slug(kind.get('stream') or 'none')}",
            f"our_kind_{slug(kind.get('kind'))}",
            f"our_loc_{slug(loc or 'none')}",
        ]
    )


def features(parts_list, forms_list):
    """The toolkit's text features (cleaned body + its req_/loc_/tpl_ words) plus our engine's words, one per email."""
    df = pd.DataFrame(
        {
            "email_body": [p["body"] for p in parts_list],
            "email_subject": [p["subject"] for p in parts_list],
        }
    )
    ours = pd.Series(
        [our_words(p, f) for p, f in zip(parts_list, forms_list, strict=False)], index=df.index
    )
    return toolkit.build_text(df) + " " + ours


def embed_texts(parts_list, forms_list):
    """The text the meaning model embeds, one per email: subject + body + our engine's words (see ensemble.py)."""
    return [
        ens.embed_text(p, our_words(p, f)) for p, f in zip(parts_list, forms_list, strict=False)
    ]


# ---------------------------------------------------------------- the trained model
class FieldModel:
    """The trained bundle saved by ceva-train (a dict loaded with joblib).

    Keys: cat, sub (the words model), t_cat, t_sub, manual (its own 97% lines, used when it works alone), and
    optionally "embed": {model, cat, sub (the meaning model), t_cat, t_sub, manual (the ENSEMBLE's lines)}.
    """

    def __init__(self, bundle, embed_fn=None):
        """Keep the bundle; embed_fn(texts) -> vectors replaces Ollama (tests), default is Ollama."""
        self.b = bundle
        self.embed_fn = embed_fn
        self.note = ""  # what happened on the last call (for example: Ollama not reachable)

    @classmethod
    def load(cls, path, test_start=None):
        """Returns (model or None, reason). The helper falls back to rules only when the model cannot be used."""
        # joblib files can run code when loaded, so only ever load the file that ceva-train made on
        # this laptop (in the local, git-ignored data folder). Never load a model file received from elsewhere.
        path = Path(path)
        if not path.exists():
            return None, "no model yet: run ceva-train"
        try:
            bundle = joblib.load(path)
        except Exception as error:  # half-written file, other library versions, ...
            return (
                None,
                f"the model file could not be read ({type(error).__name__}): run ceva-train again",
            )
        if bundle.get("sklearn_version") != sklearn.__version__:
            return None, (
                f"the model was trained with scikit-learn {bundle.get('sklearn_version')}, this computer has "
                f"{sklearn.__version__}: run ceva-train again"
            )
        if test_start is not None and bundle.get("test_start") != str(
            pd.Timestamp(test_start).date()
        ):
            return (
                None,
                "the model was trained with another test start (CEVA_TEST_START): run ceva-train again",
            )
        return cls(bundle), ""

    @property
    def has_meaning(self):
        """True when the bundle holds the meaning model too (then the two models vote together)."""
        return "embed" in self.b

    def describe(self):
        """One line for the sidebar: which sources decide the Category and the Subcategory."""
        if self.has_meaning:
            return f"our rules + the words model + the meaning model ({self.b['embed']['model']}) check each other"
        return "our rules + the words model check each other (B with C)"

    def _vectors(self, parts_list, forms_list):
        """Embed the emails for the meaning model; None (and a note) when Ollama is not reachable."""
        e = self.b["embed"]
        fn = self.embed_fn or (lambda texts: ens.ollama_embed(texts, e["model"]))
        try:
            vectors = np.asarray(fn(embed_texts(parts_list, forms_list)), dtype=np.float32)
        except OSError as error:
            self.note = (
                f"the words model worked alone for this email: Ollama ({e['model']}) is not reachable "
                f"({type(error).__name__})"
            )
            return None
        self.note = ""
        return vectors

    def guess_many(self, parts_list, forms_list, index=None, vectors=None):
        """For each email: the models' best guess (before the line) and what they fill in (after it).

        vectors: the embeddings of these emails when already known (training and our comparison script); otherwise they are
        made here. Without the meaning model, or without Ollama, the words model answers alone with its own lines.
        """
        feat = features(parts_list, forms_list)
        if index is not None:
            feat.index = index
        rows = pd.DataFrame({"feat": feat})
        pred = None
        if self.has_meaning:
            if vectors is None:
                vectors = self._vectors(parts_list, forms_list)
            if vectors is not None:
                e = self.b["embed"]
                pred = ens.predict_ensemble(
                    rows, np.asarray(vectors), self.b["cat"], self.b["sub"], e["cat"], e["sub"]
                )
                filled = toolkit.apply_fill_flags(pred, e["t_cat"], e["t_sub"], e["manual"])
        if pred is None:
            pred = toolkit.predict(rows, self.b["cat"], self.b["sub"])
            filled = toolkit.apply_fill_flags(
                pred, self.b["t_cat"], self.b["t_sub"], self.b["manual"]
            )
        return pd.DataFrame(
            {
                "best_cat": pred["pred_category"],
                "best_sub": pred["pred_subcategory"],
                "conf_cat": pred["conf_category"],
                "conf_sub": pred["conf_subcategory"],
                "fill_cat": pred["pred_category"].where(filled["fill_category"]),
                "fill_sub": pred["pred_subcategory"].where(filled["fill_subcategory"]),
            },
            index=feat.index,
        )

    def apply(self, props, parts, form):
        """Run the models on one email and combine them with our rule proposals (B). Returns props, choices, guess."""
        g = self.guess_many([parts], [form]).iloc[0].to_dict()
        new_props, choices = check_each_other(props, g)
        return new_props, choices, g


# ---------------------------------------------------------------- B: our rule and the models check each other
def _same(a, b):
    return (
        a is not None
        and b is not None
        and not pd.isna(a)
        and not pd.isna(b)
        and str(a).lower().strip() == str(b).lower().strip()
    )


def _value(x):
    return None if x is None or pd.isna(x) else x


def _unique(values):
    """Non-empty values once each, in order (the same name can come from the rule and from the model)."""
    return list(dict.fromkeys(v for v in values if v is not None))


def check_each_other(props, g):
    """Combine our rule proposals with the models' guess (B): keep, fill in, or give choices.

    props: our proposals {field: (value, source, evidence)}; g: one row of FieldModel.guess_many.
    Returns (props, choices). choices holds, for the agent, the values to choose from when rule
    and model disagree:
    {"Category": [...], "Subcategory": [...], "pairs": [(who, category, subcategory), ...]}.
    Same decisions as in our comparison script (not in this package).
    """
    props = dict(props)
    choices = {}
    rule_cat = props.get(CAT, (None,))[0]
    rule_sub = props.get(SUB, (None,))[0]
    sure = lambda conf: f"{100 * conf:.0f}% sure"  # noqa: E731
    model_evidence = "the words of the whole email"
    if rule_cat is not None:
        if _same(rule_cat, g["best_cat"]):  # rule and model agree on the Category: keep it
            props[CAT] = (
                rule_cat,
                f"{props[CAT][1]}; model agrees ({sure(g['conf_cat'])})",
                props[CAT][2],
            )
            if rule_sub is not None:
                if _same(rule_sub, g["best_sub"]):
                    props[SUB] = (rule_sub, f"{props[SUB][1]}; model agrees", props[SUB][2])
                else:  # they disagree on the Subcategory: agent chooses
                    choices[SUB] = _unique([rule_sub, _value(g["best_sub"])])
                    props.pop(SUB, None)
            elif _value(g["fill_sub"]) and _same(g["fill_cat"], rule_cat):
                props[SUB] = (
                    g["fill_sub"],
                    f"model ({sure(g['conf_sub'])}), under the agreed Category",
                    model_evidence,
                )
        else:  # they disagree on the Category: agent chooses
            choices[CAT] = _unique([rule_cat, _value(g["best_cat"])])
            choices[SUB] = _unique([rule_sub, _value(g["best_sub"])])
            choices["pairs"] = [
                ("our rule", rule_cat, rule_sub),
                ("the model", _value(g["best_cat"]), _value(g["best_sub"])),
            ]
            props.pop(CAT, None)
            props.pop(SUB, None)
    else:  # no rule: the model alone, only when it is sure
        props.pop(SUB, None)
        if _value(g["fill_cat"]):
            props[CAT] = (g["fill_cat"], f"model ({sure(g['conf_cat'])})", model_evidence)
            if _value(g["fill_sub"]):
                props[SUB] = (g["fill_sub"], f"model ({sure(g['conf_sub'])})", model_evidence)
    return props, choices

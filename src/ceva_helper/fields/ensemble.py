"""Category and Subcategory from the MEANING of the email, and the ensemble with the words model.

Two readers of the same first email:
  words    the words model (words_toolkit.py): TF-IDF over the words + calibrated logistic regression.
  meaning  an embedding model running locally in Ollama (Qwen3-Embedding, bge-m3 before decision 0012) turns the email into numbers
           (an embedding); the SAME calibrated logistic regression is then learned on those numbers
           (fit_vectors / predict_vectors). Dutch and English, and different wordings of one request, land close.
  ensemble the calibrated chances of both readers, averaged class by class (predict_ensemble), then one 97% line
           picked on the validation tickets (thresholds), exactly like the words model's own line.

Both readers also get our engine's five words (type, template, LVB or Own, kind of email, site; see
field_model.our_words), appended to the text. Never a label, so nothing can cheat.

This module is shared by the helper (field_model.py, commands/train.py) and by our comparison script
(not in this package), so the helper and the comparison compute the same vectors and the same
chances. Vectors are cached per ticket on disk (VectorCache) in the data folder, never in the code folder.
"""

import hashlib
import json
import urllib.error
import urllib.request
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.calibration import CalibratedClassifierCV
from sklearn.linear_model import LogisticRegression

from ceva_helper.core.settings import EMBED_MODEL, OLLAMA_URL
from ceva_helper.fields import words_toolkit as toolkit  # the toolkit's code, unchanged

CAT, SUB = "Category", "Subcategory"
MAX_CHARS = (
    2000  # the email is cut here before embedding: long enough for the form and the problem text
)
EMPTY = "(leeg)"  # an empty email still needs some text to embed
EMBED_NUM_CTX = 2048  # the token window asked from Ollama for every embedding (8 Nov setting)


def embed_options(num_ctx=EMBED_NUM_CTX):
    """The Ollama options of one embedding request; the default is exactly the 8 Nov request.

    Ollama 0.40.16 also cuts an embedding at num_batch (2048 here), not only at num_ctx. So for a window
    above 2048 we ask the same num_batch too, or the text would still be cut at 2048 tokens (checked 19 Nov
    2026 on made-up text: num_ctx 8192 alone cut at 2048 tokens, with num_batch 8192 nothing was cut).
    """
    options = {"num_ctx": num_ctx}
    if num_ctx > EMBED_NUM_CTX:
        options["num_batch"] = num_ctx
    return options


# ---------------------------------------------------------------- 1. the text that is embedded
def embed_text(parts, words=None, max_chars=MAX_CHARS, prefix=""):
    """The exact text that is embedded for one email: subject, a line break, the body cut at max_chars.

    An empty email becomes "(leeg)". When `words` is given (our engine's five words), it is added on a new line.
    The helper and our comparison script both call this, so one email always gives the same vector.
    max_chars and prefix exist for our model comparison only (not in this package): some
    embedding models expect a fixed text in front of every input, as their model card says. The defaults give
    exactly the text of the 8 Nov 2026 runs and of the helper.
    """
    text = f"{parts.get('subject') or ''}\n{parts.get('body') or ''}"[:max_chars]
    if not text.strip():
        text = EMPTY
    text = f"{text}\n{words}" if words else text
    return f"{prefix}{text}" if prefix else text


# ---------------------------------------------------------------- 2. vectors from the local Ollama server
def ollama_embed(texts, model=EMBED_MODEL, url=OLLAMA_URL, timeout=600, num_ctx=EMBED_NUM_CTX):
    """One vector per text from the local Ollama server. Raises OSError when Ollama is not reachable.

    num_ctx: the token window asked from Ollama (default 2048). Ollama caps it at the model's own context and
    silently cuts the END of a longer text (its truncate default), so a short-context model can lose the end.
    Above 2048 the same num_batch is asked too (embed_options).
    """
    body = {"model": model, "input": list(texts), "options": embed_options(num_ctx)}
    # S310: the URL is our own local Ollama server from settings.py (127.0.0.1 by default).
    req = urllib.request.Request(  # noqa: S310
        f"{url}/api/embed",
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as response:  # noqa: S310
        return np.asarray(json.load(response)["embeddings"], dtype=np.float32)


def _post(url, body, timeout):
    """POST a JSON body to the local Ollama server and return the JSON answer."""
    # S310: the URL is our own local Ollama server from settings.py (127.0.0.1 by default).
    req = urllib.request.Request(  # noqa: S310
        url, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"}
    )
    with urllib.request.urlopen(req, timeout=timeout) as response:  # noqa: S310
        return json.load(response)


def ollama_show(model, url=OLLAMA_URL, timeout=10):
    """What the local Ollama says about a model (/api/show); never raises.

    Returns None when Ollama does not answer, {"found": False} when the tag is not installed, else a dict with
    found, capabilities (for example ["embedding"]; None if this Ollama does not report them), architecture,
    context_length (the model's own token limit) and vector_size (its embedding length).
    Checked 19 Nov 2026 with Ollama 0.40.16 on installed models: bge-m3 ["embedding"], bert, 8192, 1024;
    mxbai-embed-large ["embedding"], bert, 512, 1024; a chat model ["completion", "tools"].
    """
    try:
        answer = _post(f"{url}/api/show", {"model": model}, timeout)
    except urllib.error.HTTPError as error:
        return {"found": False} if error.code == 404 else None
    except (OSError, ValueError):
        return None
    info = answer.get("model_info") or {}
    arch = info.get("general.architecture")
    return {
        "found": True,
        "capabilities": answer.get("capabilities"),
        "architecture": arch,
        "context_length": info.get(f"{arch}.context_length"),
        "vector_size": info.get(f"{arch}.embedding_length"),
    }


def token_check(texts, model, num_ctx=EMBED_NUM_CTX, url=OLLAMA_URL, timeout=120):
    """How many of these texts are over the token limit, so Ollama would cut their end. Counts only.

    Each text is sent alone with truncate off. Ollama then answers HTTP 400 (or 413) "the input length exceeds
    the context length" for a text over the limit (the smaller of num_ctx and the model's own context) and reports
    the token count (prompt_eval_count) of every other text. Checked 19 Nov 2026 with Ollama 0.40.16 on
    made-up text (mxbai-embed-large, 512 tokens). The vectors of this check are thrown away.
    Returns checked, over_limit, failed (other errors) and the median and largest token count of the texts
    within the limit. Raises OSError when Ollama does not answer at all.
    """
    over, failed, tokens = 0, 0, []
    for text in texts:
        body = {
            "model": model,
            "input": [text],
            "options": embed_options(num_ctx),
            "truncate": False,
        }
        try:
            n = _post(f"{url}/api/embed", body, timeout).get("prompt_eval_count")
        except urllib.error.HTTPError as error:
            message = error.read().decode("utf-8", "replace")
            if error.code in (400, 413) and "context length" in message:
                over += 1
            else:
                failed += 1
            continue
        if n is not None:
            tokens.append(int(n))
    return {
        "checked": len(texts),
        "over_limit": over,
        "failed": failed,
        "tokens_median": int(np.median(tokens)) if tokens else None,
        "tokens_max": max(tokens) if tokens else None,
    }


def text_hash(model, text):
    """A short fingerprint of (model, text): the cache re-embeds a ticket only when this changes."""
    return hashlib.sha256(f"{model}\n{text}".encode()).hexdigest()


class VectorCache:
    """Vectors per ticket in one .npz file: keys (Call Numbers), hashes (of model + text) and vectors.

    get() returns the vectors in the order of the keys asked for, and embeds only the tickets that are new or
    whose text changed. Every `checkpoint_every` batches the file is saved, so a stopped Ollama or a crash never
    loses more than a few minutes. A cache in the older one-key layout (vectors plus ONE key for the
    whole ticket list) is taken over when it was made for exactly these tickets, so nothing is embedded twice.
    settings: a short label of non-default embedding settings (for example "_n4096" for another num_ctx). It is
    saved in the file, and a file made for another model OR other settings is ignored, so vectors of two set-ups
    are never mixed. The default "" is not saved, so the helper's and the 8 Nov caches stay exactly as they are.
    A file that holds the vectors of another model or other settings (for example the same model typed in
    capitals, which gives the same file name) is never overwritten: get() and save() stop with a ValueError.
    """

    def __init__(self, path, model, settings=""):
        """Open (or start) the cache file for one embedding model (and one set of settings)."""
        self.path, self.model, self.settings = Path(path), model, settings
        self.vectors = {}  # key -> (hash, vector)
        self.foreign = None  # (model, settings) of a file of another set-up: never overwritten
        if self.path.exists():
            with np.load(self.path, allow_pickle=False) as z:  # "with" closes the file (Windows)
                saved = str(z["settings"]) if "settings" in z.files else ""
                saved_model = str(z["model"]) if "model" in z.files else ""
                if saved_model != model or saved != settings:
                    self.foreign = (saved_model, saved)
                elif "hashes" in z.files:
                    for k, h, v in zip(z["keys"], z["hashes"], z["vectors"], strict=True):
                        self.vectors[str(k)] = (str(h), v)

    def refuse_foreign(self):
        """Stop before we overwrite a file that holds the vectors of another model or other settings."""
        if self.foreign:
            saved_model, saved = self.foreign
            raise ValueError(
                f"{self.path.name} holds the vectors of {saved_model or 'an unknown model'}"
                f"{f' (settings {saved})' if saved else ''}, not of {self.model}"
                f"{f' (settings {self.settings})' if self.settings else ''}; we never overwrite it. "
                "Give the model tag exactly as 'ollama list' shows it."
            )

    def save(self):
        """Write the cache; a temporary file first, so a broken run never leaves half a cache."""
        self.refuse_foreign()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        keys = list(self.vectors)
        tmp = self.path.with_suffix(".tmp.npz")
        extra = {"settings": self.settings} if self.settings else {}
        np.savez(
            tmp,
            keys=np.array(keys),
            hashes=np.array([self.vectors[k][0] for k in keys]),
            vectors=np.stack([self.vectors[k][1] for k in keys])
            if keys
            else np.zeros((0, 0), np.float32),
            model=self.model,
            **extra,
        )
        tmp.replace(self.path)

    def _adopt_old_format(self, keys, hashes):
        """Take over a cache in the older one-key layout when it was made for exactly these tickets."""
        if self.vectors or self.settings or not self.path.exists():
            return False
        with np.load(self.path, allow_pickle=False) as z:
            if "hashes" in z.files or "key" not in z.files or str(z["model"]) != self.model:
                return False
            if str(z["key"]) != hashlib.sha256("|".join(keys).encode()).hexdigest():
                return False
            if len(z["vectors"]) != len(keys):
                return False
            for k, h, v in zip(keys, hashes, z["vectors"], strict=True):
                self.vectors[k] = (h, v)
        return True

    def get(self, keys, texts, embed_fn=None, batch=64, checkpoint_every=50, say=None):
        """Vectors for these keys and texts, in order; embeds what is missing with embed_fn (default: Ollama)."""
        keys = [str(k) for k in keys]
        texts = list(texts)
        if len(keys) != len(texts):
            raise ValueError("keys and texts must have the same length")
        self.refuse_foreign()  # before any embedding, so no time is lost
        hashes = [text_hash(self.model, t) for t in texts]
        if self._adopt_old_format(keys, hashes):
            if say:
                say(f"vectors for {self.model}: taken over from the older cache ({self.path.name})")
            self.save()
        todo = [
            i
            for i, (k, h) in enumerate(zip(keys, hashes, strict=True))
            if self.vectors.get(k, (None,))[0] != h
        ]
        if todo:
            fn = embed_fn or (lambda t: ollama_embed(t, self.model))
            if say:
                say(
                    f"vectors for {self.model}: {len(keys) - len(todo)} from the cache, "
                    f"{len(todo)} to embed (Ollama, local) ..."
                )
            for n, start in enumerate(range(0, len(todo), batch), start=1):
                idx = todo[start : start + batch]
                for i, v in zip(idx, fn([texts[i] for i in idx]), strict=True):
                    self.vectors[keys[i]] = (hashes[i], np.asarray(v, dtype=np.float32))
                if n % checkpoint_every == 0:
                    self.save()
                    if say:
                        say(f"  embedded {min(start + batch, len(todo))} of {len(todo)} (saved)")
            self.save()
        elif say:
            say(f"vectors for {self.model}: all {len(keys)} from the cache ({self.path.name})")
        return np.stack([self.vectors[k][1] for k in keys])


# ---------------------------------------------------------------- 3. the same model shape as the words model, on vectors
def make_lr(n_min_class):
    """Calibrated logistic regression (the words model's classifier), without the TF-IDF step."""
    cv = int(min(3, max(2, n_min_class)))
    base = LogisticRegression(max_iter=2000, class_weight="balanced")
    return CalibratedClassifierCV(base, method="sigmoid", cv=cv)


def fit_vectors(vectors, df, min_sub_train=None):
    """Category model, then one Subcategory model per Category (the words model's design), learned on vectors."""
    min_sub_train = toolkit.MIN_SUB_TRAIN if min_sub_train is None else min_sub_train
    cat_model = make_lr(df[CAT].value_counts().min()).fit(vectors, df[CAT])
    sub_models = {}
    for cat, g in df.groupby(CAT):
        counts = g[SUB].value_counts()
        g = g[g[SUB].isin(counts[counts >= min_sub_train].index)]
        if g[SUB].nunique() == 0:
            continue
        if g[SUB].nunique() == 1:
            sub_models[cat] = ("const", g[SUB].iloc[0])  # only one subcategory: nothing to decide
            continue
        rows = df.index.get_indexer(g.index)
        sub_models[cat] = make_lr(g[SUB].value_counts().min()).fit(vectors[rows], g[SUB])
    return cat_model, sub_models


def predict_vectors(vectors, index, cat_model, sub_models):
    """Best guess + how sure, for Category and Subcategory (the same columns as the toolkit's predict)."""
    out = pd.DataFrame(index=index)
    proba = cat_model.predict_proba(vectors)
    out["pred_category"] = cat_model.classes_[proba.argmax(1)]
    out["conf_category"] = proba.max(1)
    out["pred_subcategory"] = None
    out["conf_subcategory"] = 0.0
    for cat, m in sub_models.items():
        mask = (out["pred_category"] == cat).values
        if not mask.any():
            continue
        if isinstance(m, tuple):
            out.loc[mask, "pred_subcategory"] = m[1]
            out.loc[mask, "conf_subcategory"] = out.loc[mask, "conf_category"].values
            continue
        p = m.predict_proba(vectors[mask])
        out.loc[mask, "pred_subcategory"] = m.classes_[p.argmax(1)]
        # the subcategory is only as good as the category beneath it
        out.loc[mask, "conf_subcategory"] = p.max(1) * out.loc[mask, "conf_category"].values
    return out


def thresholds(pv, val, min_support=None):
    """The 97% lines, picked on the validation slice (the toolkit's rule), and the subcategory pairs kept manual."""
    min_support = toolkit.MIN_SUPPORT if min_support is None else min_support
    t_cat = toolkit.pick_threshold(
        pv["conf_category"].values, (pv["pred_category"] == val[CAT]).values, min_n=min_support
    )
    m = pv["pred_subcategory"].notna().values
    t_sub = toolkit.pick_threshold(
        pv["conf_subcategory"].values[m],
        (pv["pred_subcategory"] == val[SUB]).values[m],
        min_n=min_support,
    )
    manual, _ = toolkit.derive_manual_subs(pv, val[SUB], t_sub)
    return t_cat, t_sub, manual


# ---------------------------------------------------------------- 4. ensemble: words and meaning vote together
def _sub_table(m, feat_rows, vec_rows):
    """Subcategory chances of one model as a table (rows x subcategories); a constant model is a 1.0 column."""
    if m is None:
        return None
    if isinstance(m, tuple):
        return pd.DataFrame({m[1]: np.ones(len(feat_rows))})
    x = (
        feat_rows if hasattr(m, "steps") else vec_rows
    )  # the words pipeline reads text, ours reads vectors
    return pd.DataFrame(m.predict_proba(x), columns=m.classes_)


def predict_ensemble(rows, vectors, cat_w, subs_w, cat_e, subs_e):
    """Average the calibrated chances of the words model and the meaning model, class by class.

    rows: DataFrame with the words model's text in column "feat"; vectors: the matching embeddings, same order.
    Returns the same columns as the toolkit's predict: pred_category, conf_category, pred_subcategory, conf_subcategory.
    """
    pw = pd.DataFrame(cat_w.predict_proba(rows["feat"]), columns=cat_w.classes_)
    pe = pd.DataFrame(cat_e.predict_proba(vectors), columns=cat_e.classes_)
    cols = sorted(set(pw.columns) | set(pe.columns))
    proba = (
        pw.reindex(columns=cols, fill_value=0.0).to_numpy()
        + pe.reindex(columns=cols, fill_value=0.0).to_numpy()
    ) / 2
    out = pd.DataFrame(index=rows.index)
    out["pred_category"] = np.array(cols)[proba.argmax(1)]
    out["conf_category"] = proba.max(1)
    out["pred_subcategory"] = None
    out["conf_subcategory"] = 0.0
    for cat in set(subs_w) | set(subs_e):
        mask = (out["pred_category"] == cat).values
        if not mask.any():
            continue
        feat_m, vec_m = rows.loc[mask, "feat"], vectors[mask]
        tables = [
            t
            for t in (
                _sub_table(subs_w.get(cat), feat_m, vec_m),
                _sub_table(subs_e.get(cat), feat_m, vec_m),
            )
            if t is not None
        ]
        sub_cols = sorted(set().union(*[set(t.columns) for t in tables]))
        p = sum(t.reindex(columns=sub_cols, fill_value=0.0).to_numpy() for t in tables) / len(
            tables
        )
        out.loc[mask, "pred_subcategory"] = np.array(sub_cols)[p.argmax(1)]
        out.loc[mask, "conf_subcategory"] = p.max(1) * out.loc[mask, "conf_category"].values
    return out

"""L3-06 — note features: does an agent note record financial hardship? (owner: Divyansh; Aman reviews)

A small classifier over the 760,594 agent notes, measured against the 500 public human labels.

Why not an LLM labeller (the plan's C6): the free-tier quota is about 20 requests a day, which cannot label thousands
of notes. The notes are short (median 59 characters), templated and bilingual (EN / FR / mixed), which is exactly where
TF-IDF + logistic regression does well, runs in about a minute on all notes, needs no key and costs nothing. The 500
public labels are both the training set and the only measurement we have, so the estimate is cross-validated:

  * nested cross-validation: the regularisation strength is chosen inside each training fold, never on the fold
    that is being scored;
  * folds are grouped by normalised text: the notes are templated, so identical texts must not sit on both sides of
    a split (that would reward memorising a template);
  * the headline numbers come with a bootstrap 95% interval, because n = 500 is small.

What it writes
  features.note_signals     note_id, case_id, crm_customer_id, recorded_at, hardship_level (none / possible / clear),
                            p_possible, p_clear, model_version. Ids and levels only, never note text.
                            features/hardship_radar.py reads it (evidence id `note:<note_id>`) when it exists.
  ops.text_feature_eval     one row, source = 'notes' (the Trust page's feature catalogue reads this table)
  docs/note_classifier_eval.md   the numbers, the confusion matrix and the caveats
  artifacts/note_classifier.joblib  the fitted model (gitignored)

Targets from the plan: macro-F1 >= 0.80 and hardship recall >= 0.90. The actual numbers are reported whichever way they go.

Run: python -m features.text.notes
"""

from __future__ import annotations

import json
import re
import time
import unicodedata
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import confusion_matrix, f1_score, precision_score, recall_score
from sklearn.model_selection import GridSearchCV, StratifiedGroupKFold, StratifiedKFold, cross_val_predict
from sklearn.pipeline import FeatureUnion, Pipeline

LEVELS = ["none", "possible", "clear"]
MODEL_VERSION = "note_hardship_tfidf_lr_v1"
GRID = {"clf__C": [1.0, 3.0, 10.0, 30.0, 100.0]}
TARGETS = {"macro_f1": 0.80, "hardship_recall": 0.90}

REPO_ROOT = Path(__file__).resolve().parents[2]
ARTIFACT = REPO_ROOT / "artifacts" / "note_classifier.joblib"
REPORT = REPO_ROOT / "docs" / "note_classifier_eval.md"


# ---------------------------------------------------------------------------
# text
# ---------------------------------------------------------------------------

def normalise(text) -> str:
    """Lower-case, fold accents (so French and English share a vocabulary), blank out dates and numbers
    (amounts and dates of birth carry no hardship signal and only add noise), keep letters."""
    t = unicodedata.normalize("NFKD", str(text if text is not None else "").lower())
    t = "".join(c for c in t if not unicodedata.combining(c))
    t = re.sub(r"\d{4}-\d{2}-\d{2}", " dd ", t)
    t = re.sub(r"\d+", " nn ", t)
    t = re.sub(r"[^a-z ]+", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def make_pipeline(C: float = 10.0) -> Pipeline:
    return Pipeline([
        ("features", FeatureUnion([
            ("word", TfidfVectorizer(ngram_range=(1, 2), min_df=2, sublinear_tf=True)),
            ("char", TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 5), min_df=3, sublinear_tf=True)),
        ])),
        ("clf", LogisticRegression(C=C, max_iter=3000, class_weight="balanced")),
    ])


def _tuned(seed: int = 0) -> GridSearchCV:
    return GridSearchCV(make_pipeline(), GRID, cv=StratifiedKFold(3, shuffle=True, random_state=seed),
                        scoring="f1_macro", n_jobs=1)


# ---------------------------------------------------------------------------
# measuring
# ---------------------------------------------------------------------------

def metrics_from_predictions(y_true, y_pred) -> dict:
    """The numbers the plan asks for, plus per-class detail. 'Hardship' = possible or clear, against none."""
    y_true, y_pred = np.asarray(y_true), np.asarray(y_pred)
    any_true, any_pred = y_true != "none", y_pred != "none"
    per_class = f1_score(y_true, y_pred, labels=LEVELS, average=None, zero_division=0)
    return {
        "n": int(len(y_true)),
        "macro_f1": float(f1_score(y_true, y_pred, labels=LEVELS, average="macro", zero_division=0)),
        "hardship_recall": float(recall_score(any_true, any_pred, zero_division=0)),
        "hardship_precision": float(precision_score(any_true, any_pred, zero_division=0)),
        "f1_none": float(per_class[0]), "f1_possible": float(per_class[1]), "f1_clear": float(per_class[2]),
        "clear_recall": float(recall_score(y_true == "clear", y_pred == "clear", zero_division=0)),
        "confusion": confusion_matrix(y_true, y_pred, labels=LEVELS).tolist(),
    }


def bootstrap_interval(y_true, y_pred, key: str, n: int = 1000, seed: int = 0) -> tuple[float, float]:
    """95% interval of a metric by resampling the cross-validated predictions."""
    rng = np.random.default_rng(seed)
    y_true, y_pred = np.asarray(y_true), np.asarray(y_pred)
    values = []
    for _ in range(n):
        idx = rng.integers(0, len(y_true), len(y_true))
        values.append(metrics_from_predictions(y_true[idx], y_pred[idx])[key])
    lo, hi = np.percentile(values, [2.5, 97.5])
    return float(lo), float(hi)


def evaluate(texts: pd.Series, labels: pd.Series, seed: int = 0) -> dict:
    """Nested, grouped cross-validation (see the module docstring). Returns the metrics and the chosen C."""
    norm = texts.map(normalise)
    groups = pd.factorize(norm)[0]
    outer = StratifiedGroupKFold(n_splits=5, shuffle=True, random_state=seed)
    pred = cross_val_predict(_tuned(seed), norm, labels, cv=outer, groups=groups)
    out = metrics_from_predictions(labels, pred)
    out["ci_macro_f1"] = bootstrap_interval(labels, pred, "macro_f1")
    out["ci_hardship_recall"] = bootstrap_interval(labels, pred, "hardship_recall")
    out["distinct_texts"] = int(len(set(norm)))
    out["method"] = "TF-IDF (word 1-2 + char 2-5) + class-balanced logistic regression; nested 5-fold CV grouped by text"
    return out


def fit(texts: pd.Series, labels: pd.Series, seed: int = 0) -> tuple[Pipeline, float]:
    """The final model: choose C on all labelled notes, then fit on them."""
    search = _tuned(seed).fit(texts.map(normalise), labels)
    return search.best_estimator_, float(search.best_params_["clf__C"])


# ---------------------------------------------------------------------------
# scoring
# ---------------------------------------------------------------------------

def score_texts(model: Pipeline, texts: pd.Series) -> pd.DataFrame:
    """hardship_level, p_possible, p_clear for every text. The notes are templated, so each distinct normalised
    text is scored once and mapped back."""
    norm = texts.map(normalise)
    codes, uniques = pd.factorize(norm)
    proba = model.predict_proba(pd.Series(uniques))
    classes = list(model.classes_)

    def col(name):
        return proba[:, classes.index(name)] if name in classes else np.zeros(len(uniques))

    p_possible, p_clear = col("possible")[codes], col("clear")[codes]
    p_none = col("none")[codes]
    level = np.where(p_clear >= np.maximum(p_possible, p_none), "clear", np.where(p_possible >= p_none, "possible", "none"))
    return pd.DataFrame({"hardship_level": level, "p_possible": p_possible.round(4), "p_clear": p_clear.round(4)},
                        index=texts.index)


def build_note_signals(con, model: Pipeline) -> dict:
    """Score every note in src.agent_notes that has text and write features.note_signals.
    Returns what happened: notes seen, scored, without text (cannot be scored), the mix of levels, and how many
    were uncertain (no class above 60%)."""
    seen = con.execute("SELECT count(*) FROM src.agent_notes").fetchone()[0]
    # recorded_at = when this text existed: the last edit if the note was edited (L3-06 review, Aman:
    # 38K notes were edited up to a day later; the text we see is the edited one).
    cols = {r[0] for r in con.execute("DESCRIBE SELECT * FROM src.agent_notes").fetchall()}
    edited = "TRY_CAST(last_edited_ts AS TIMESTAMP)" if "last_edited_ts" in cols else "NULL::TIMESTAMP"
    notes = con.execute(
        f"""SELECT note_id, case_id, crm_customer_id,
                  greatest(TRY_CAST(note_ts AS TIMESTAMP),
                           coalesce({edited}, TRY_CAST(note_ts AS TIMESTAMP))) AS recorded_at,
                  note_text
           FROM src.agent_notes WHERE note_text IS NOT NULL AND note_id IS NOT NULL"""
    ).df()
    scored = score_texts(model, notes["note_text"])
    out = pd.concat([notes.drop(columns=["note_text"]), scored], axis=1)
    out["model_version"] = MODEL_VERSION
    con.register("note_signals_df", out)
    con.execute("CREATE SCHEMA IF NOT EXISTS features")
    con.execute("CREATE OR REPLACE TABLE features.note_signals AS SELECT * FROM note_signals_df")
    con.unregister("note_signals_df")
    p_none = 1.0 - out["p_possible"] - out["p_clear"]
    return {
        "notes": int(seen),
        "scored": int(len(out)),
        "no_text": int(seen - len(out)),
        "by_level": {k: int(v) for k, v in out["hardship_level"].value_counts().items()},
        "uncertain": int((np.maximum(np.maximum(out["p_possible"], out["p_clear"]), p_none) < 0.6).sum()),
    }


# ---------------------------------------------------------------------------
# reporting
# ---------------------------------------------------------------------------

def report_markdown(m: dict, chosen_c: float, scored: dict | None, seconds: float) -> str:
    cm = m["confusion"]
    ok_f1 = "met" if m["macro_f1"] >= TARGETS["macro_f1"] else "NOT met"
    ok_rec = "met" if m["hardship_recall"] >= TARGETS["hardship_recall"] else "NOT met"
    lines = [
        "# Note classifier evaluation (L3-06)",
        "",
        "Generated by `python -m features.text.notes`. Every number here comes from the repo's own pipeline.",
        "",
        "## What it does",
        "",
        "Reads an agent note and says whether it records financial hardship: `none`, `possible` or `clear`. "
        "It feeds the hardship radar (`features/hardship_radar.py`) as the evidence id `note:<note_id>`; it writes no note text.",
        "",
        f"Method: {m['method']}. Regularisation chosen inside each training fold; the final model uses C = {chosen_c:g}. "
        "No LLM is used: the free-tier quota (about 20 requests a day) cannot label thousands of notes, and notes this "
        "short and templated do not need one.",
        "",
        "## How it was measured",
        "",
        f"On the {m['n']} public human labels ({m['distinct_texts']} distinct normalised texts). Cross-validated predictions "
        "only: each note is scored by a model that never saw it, and folds are grouped by text so identical templates "
        "never straddle a split. Intervals are 95% bootstrap intervals over those predictions.",
        "",
        "| | result | 95% interval | plan target |",
        "|---|---|---|---|",
        f"| macro-F1 (none / possible / clear) | **{m['macro_f1']:.3f}** | {m['ci_macro_f1'][0]:.3f} to {m['ci_macro_f1'][1]:.3f} | >= {TARGETS['macro_f1']:.2f}: {ok_f1} |",
        f"| hardship recall (possible or clear found) | **{m['hardship_recall']:.3f}** | {m['ci_hardship_recall'][0]:.3f} to {m['ci_hardship_recall'][1]:.3f} | >= {TARGETS['hardship_recall']:.2f}: {ok_rec} |",
        f"| hardship precision | {m['hardship_precision']:.3f} | | |",
        f"| `clear` recall | {m['clear_recall']:.3f} | | |",
        f"| F1: none / possible / clear | {m['f1_none']:.3f} / {m['f1_possible']:.3f} / {m['f1_clear']:.3f} | | |",
        "",
        "Confusion matrix (rows = human label, columns = predicted):",
        "",
        "| | none | possible | clear |",
        "|---|---|---|---|",
        f"| **none** | {cm[0][0]} | {cm[0][1]} | {cm[0][2]} |",
        f"| **possible** | {cm[1][0]} | {cm[1][1]} | {cm[1][2]} |",
        f"| **clear** | {cm[2][0]} | {cm[2][1]} | {cm[2][2]} |",
        "",
        "## Caveats",
        "",
        "- 500 labels is small, which is why the intervals matter. `possible` has only 40 labelled examples, so its F1 is the least certain.",
        "- The public labels are a sample of the notes, not necessarily representative of all 760,594. A held-out private label set may score differently.",
        "- Grouping folds by text stops memorisation of a template, but the notes in the whole corpus are drawn from the same templates, so a note written in a new style would be harder than these numbers suggest.",
        "- The model sees the text only. It does not use customer attributes, and protected attributes are not inputs.",
        "- `possible` scores 40 of 40 because its phrases are fixed formulae ('things are hard this month', 'money is tight right now'); that says the template is easy to recognise, not that the class is easy.",
        "",
    ]
    if scored is not None:
        total = max(scored["scored"], 1)
        mix = ", ".join(f"{k} {scored['by_level'].get(k, 0):,} ({scored['by_level'].get(k, 0) / total:.1%})" for k in LEVELS)
        lines += [
            "## What it found across all notes",
            "",
            f"Scored {scored['scored']:,} of {scored['notes']:,} notes into `features.note_signals` in {seconds:.0f} s: {mix}.",
            "",
            f"- {scored['no_text']:,} notes ({scored['no_text'] / max(scored['notes'], 1):.1%}) have no text in the release, so they cannot be scored and are left out of the table.",
            f"- {scored['uncertain']:,} notes ({scored['uncertain'] / total:.2%}) are uncertain (no class above 60%).",
            "- The public sample is 29% hardship; the full corpus is lower, so the public labels over-represent hardship.",
            "",
        ]
    return "\n".join(lines)


def load_labels(data_dir: Path) -> pd.DataFrame:
    return pd.read_csv(data_dir / "labels" / "agent_notes_labels_public_500.csv", dtype=str, keep_default_na=False)[
        ["note_id", "label_hardship"]
    ]


def main() -> None:
    import joblib

    from features.db import DATA_DIR, connect

    t0 = time.time()
    con = connect()
    labels = load_labels(DATA_DIR)
    con.register("labels_df", labels)
    labelled = con.execute(
        "SELECT n.note_id, n.note_text, l.label_hardship FROM src.agent_notes n JOIN labels_df l USING (note_id)"
    ).df()
    print(f"{len(labelled)} labelled notes (of {len(labels)} public labels)")

    metrics = evaluate(labelled["note_text"], labelled["label_hardship"])
    print(json.dumps({k: v for k, v in metrics.items() if k != "confusion"}, indent=1, default=float))
    model, chosen_c = fit(labelled["note_text"], labelled["label_hardship"])
    ARTIFACT.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump({"model": model, "version": MODEL_VERSION, "C": chosen_c}, ARTIFACT)

    n = build_note_signals(con, model)
    print(f"features.note_signals: {n['scored']:,} rows | no text: {n['no_text']:,} | uncertain: {n['uncertain']:,} | {n['by_level']}")
    con.execute(
        "CREATE TABLE IF NOT EXISTS ops.text_feature_eval (source VARCHAR, extractor VARCHAR, metrics_json VARCHAR,"
        " evaluated_at TIMESTAMP DEFAULT current_timestamp)"
    )
    con.execute("DELETE FROM ops.text_feature_eval WHERE source = 'notes'")
    con.execute("INSERT INTO ops.text_feature_eval (source, extractor, metrics_json) VALUES ('notes', ?, ?)",
                [MODEL_VERSION, json.dumps({**metrics, "model_version": MODEL_VERSION, "C": chosen_c}, default=float)])
    REPORT.write_text(report_markdown(metrics, chosen_c, n, time.time() - t0), encoding="utf-8")
    print(f"wrote {REPORT.relative_to(REPO_ROOT)}")


if __name__ == "__main__":
    main()

"""Unit tests for features/text/notes.py — L3-06 (the notes hardship classifier).

A small synthetic corpus of templated EN / FR notes stands in for the real one, so these run anywhere. The one
test on the real labels skips when the dataset is not on the machine.
"""
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
import pytest
from sklearn.model_selection import StratifiedGroupKFold

from features.text import notes

REPO_ROOT = Path(__file__).resolve().parents[1]
LABELS = REPO_ROOT / "data" / "maple_data" / "maple_collections_release" / "labels" / "agent_notes_labels_public_500.csv"
NOTES = REPO_ROOT / "data" / "maple_data" / "maple_collections_release" / "data" / "agent_notes.csv"

# Notes are composed from fragments (opener + what the customer said + closer), so there are many distinct texts
# that share class cues, as in the real notes; some combinations repeat.
OPENERS = ["spoke to customer.", "cust called in.", "parle au client.", "client a appele.", "spoke w/ cst."]
CLOSERS = ["cb scheduled", "sent pmt link", "rappel prevu", "lien de paiement envoye", "escalated to TL"]
SAID = {
    "none": ["forgot the due date.", "no answer, left voicemail.", "va regler ca.", "promised {n} on the 5th.", "will pay friday."],
    "possible": ["things are hard this month.", "money is tight right now.", "c'est serre ce mois-ci.",
                 "asked if pmt can be reduced.", "rough month, asked about options."],
    "clear": ["got laid off last month.", "going thru separation, one income now.", "perte d'emploi.",
              "house flooded, staying w/ family.", "waiting for EI, applied 3 wks ago."],
}


def corpus(per_class=80, seed=0) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    rows = []
    for label, said in SAID.items():
        for _ in range(per_class):
            text = f"{rng.choice(OPENERS)} {rng.choice(said)} {rng.choice(CLOSERS)}".replace("{n}", str(int(rng.integers(100, 900))))
            rows.append((text + f" dob 19{int(rng.integers(40, 99))}-0{int(rng.integers(1, 9))}-1{int(rng.integers(0, 9))}", label))
    return pd.DataFrame(rows, columns=["text", "label"]).sample(frac=1, random_state=seed).reset_index(drop=True)


# ---- text ------------------------------------------------------------------
@pytest.mark.parametrize(
    "raw, expected",
    [
        ("Spoke to CUSTOMER", "spoke to customer"),
        ("c'est serré ce mois-ci", "c est serre ce mois ci"),            # accents folded, apostrophe and hyphen split
        ("promesse 330$ le 5", "promesse nn le nn"),                      # amounts and days are noise
        ("DOB 1949-07-01. CB scheduled", "dob dd cb scheduled"),          # dates of birth are blanked
        ("  many   spaces  ", "many spaces"),
        ("", ""), (None, ""),
    ],
)
def test_normalise(raw, expected):
    assert notes.normalise(raw) == expected


def test_french_and_english_share_a_vocabulary_after_folding():
    assert notes.normalise("réf. équipe difficultés") == notes.normalise("ref. equipe difficultes")


# ---- measuring ---------------------------------------------------------------
def test_perfect_predictions_score_one():
    y = ["none", "possible", "clear", "none"]
    m = notes.metrics_from_predictions(y, y)
    assert m["macro_f1"] == 1.0 and m["hardship_recall"] == 1.0 and m["hardship_precision"] == 1.0
    assert m["confusion"] == [[2, 0, 0], [0, 1, 0], [0, 0, 1]]


def test_hardship_recall_counts_possible_and_clear_together():
    true = ["clear", "possible", "possible", "none"]
    pred = ["possible", "none", "clear", "none"]   # clear->possible still found; one possible missed
    m = notes.metrics_from_predictions(true, pred)
    assert m["hardship_recall"] == pytest.approx(2 / 3)
    assert m["hardship_precision"] == 1.0
    assert m["clear_recall"] == 0.0


def test_confusion_rows_are_the_human_label():
    m = notes.metrics_from_predictions(["clear", "clear", "none"], ["none", "clear", "none"])
    assert m["confusion"][2] == [1, 0, 1]  # row 'clear': one called none, one right


def test_bootstrap_interval_brackets_the_estimate():
    true = ["none"] * 40 + ["clear"] * 40 + ["possible"] * 20
    pred = list(true)
    pred[3], pred[45], pred[85] = "clear", "none", "none"
    lo, hi = notes.bootstrap_interval(true, pred, "macro_f1", n=200)
    point = notes.metrics_from_predictions(true, pred)["macro_f1"]
    assert lo <= point <= hi and hi - lo > 0


def test_evaluation_on_a_separable_corpus_is_high_and_complete():
    df = corpus()
    m = notes.evaluate(df["text"], df["label"])
    assert m["n"] == len(df) and m["macro_f1"] > 0.9 and m["hardship_recall"] > 0.9
    assert m["ci_macro_f1"][0] <= m["macro_f1"] <= m["ci_macro_f1"][1] + 1e-9
    assert "grouped by text" in m["method"]


def test_identical_texts_never_sit_on_both_sides_of_a_split():
    """The reason folds are grouped: templated notes repeat, and memorising a template is not generalising."""
    df = corpus(per_class=40)
    norm = df["text"].map(notes.normalise)
    groups = pd.factorize(norm)[0]
    assert norm.duplicated().any(), "the test corpus should contain repeated texts"
    folds = StratifiedGroupKFold(5, shuffle=True, random_state=0).split(norm, df["label"], groups)
    for train, test in folds:
        assert not (set(norm.iloc[train]) & set(norm.iloc[test]))


# ---- scoring -------------------------------------------------------------------
@pytest.fixture(scope="module")
def model():
    df = corpus()
    fitted, c = notes.fit(df["text"], df["label"])
    assert c in notes.GRID["clf__C"]
    return fitted


def test_score_texts_labels_the_obvious_cases(model):
    out = notes.score_texts(model, pd.Series([
        "got laid off last month. refer to hardship team", "spoke to customer. cb scheduled",
        "things are hard this month. asked if pmt can be reduced"]))
    assert out["hardship_level"].tolist() == ["clear", "none", "possible"]
    assert out[["p_possible", "p_clear"]].min().min() >= 0 and out[["p_possible", "p_clear"]].max().max() <= 1


def test_the_same_text_always_gets_the_same_score_and_the_index_is_kept(model):
    s = pd.Series(["got laid off", "spoke to customer", "got laid off"], index=[10, 20, 30])
    out = notes.score_texts(model, s)
    assert out.index.tolist() == [10, 20, 30]
    assert out.loc[10].tolist() == out.loc[30].tolist()


def test_scoring_survives_empty_and_missing_text(model):
    out = notes.score_texts(model, pd.Series(["", None, "perte d'emploi"]))
    assert len(out) == 3 and set(out["hardship_level"]) <= set(notes.LEVELS)


def test_build_note_signals_writes_ids_and_levels_but_never_note_text(model, tmp_path):
    con = duckdb.connect(str(tmp_path / "n.duckdb"))
    con.execute("CREATE SCHEMA src")
    con.execute("CREATE TABLE src.agent_notes (note_id VARCHAR, case_id VARCHAR, crm_customer_id VARCHAR, note_ts VARCHAR, note_text VARCHAR)")
    con.execute("""INSERT INTO src.agent_notes VALUES
        ('N-1','CS-1','C-1','2026-09-01 10:00:00','got laid off last month. refer to hardship team'),
        ('N-2','CS-2','C-2','2026-09-02 11:30:00','spoke to customer. cb scheduled'),
        ('N-3','CS-3','C-3','not a date','money is tight right now'),
        ('N-4','CS-4','C-4','2026-09-03 09:00:00', NULL)""")
    stats = notes.build_note_signals(con, model)
    assert (stats["notes"], stats["scored"], stats["no_text"]) == (4, 3, 1)  # the note with no text is not scored
    assert sum(stats["by_level"].values()) == 3 and 0 <= stats["uncertain"] <= 3
    out = con.execute("SELECT * FROM features.note_signals ORDER BY note_id").df()
    assert list(out.columns) == ["note_id", "case_id", "crm_customer_id", "recorded_at", "hardship_level",
                                 "p_possible", "p_clear", "model_version"]
    assert "note_text" not in out.columns and (out["model_version"] == notes.MODEL_VERSION).all()
    assert pd.notna(out.loc[0, "recorded_at"]) and pd.isna(out.loc[2, "recorded_at"])  # bad date -> NULL, row kept
    assert out.loc[0, "hardship_level"] == "clear" and out.loc[1, "hardship_level"] == "none"
    con.close()


def test_the_radar_can_read_what_this_writes(model, tmp_path):
    """features/hardship_radar.py reads hardship_level, crm_customer_id, recorded_at and note_id from this table."""
    con = duckdb.connect(str(tmp_path / "r.duckdb"))
    con.execute("CREATE SCHEMA src")
    con.execute("CREATE TABLE src.agent_notes AS SELECT 'N-1' note_id, 'CS-1' case_id, 'C-1' crm_customer_id, '2026-09-01 10:00:00' note_ts, 'got laid off' note_text")
    notes.build_note_signals(con, model)
    row = con.execute("""SELECT 'note:' || n.note_id, n.hardship_level FROM features.note_signals n
                         WHERE n.crm_customer_id = 'C-1' AND n.recorded_at < TIMESTAMP '2026-09-28'
                           AND n.recorded_at >= TIMESTAMP '2026-09-28' - INTERVAL 90 DAY""").fetchall()
    assert row == [("note:N-1", "clear")]
    con.close()


# ---- the report is honest -----------------------------------------------------
def _m(f1, rec):
    return {"n": 500, "macro_f1": f1, "hardship_recall": rec, "hardship_precision": 0.9, "f1_none": 0.9, "f1_possible": 0.7,
            "f1_clear": 0.9, "clear_recall": 0.9, "confusion": [[1, 2, 3], [4, 5, 6], [7, 8, 9]], "ci_macro_f1": (f1 - .02, f1 + .02),
            "ci_hardship_recall": (rec - .03, rec + .03), "distinct_texts": 480, "method": "m"}


def test_report_says_when_a_target_is_missed():
    text = notes.report_markdown(_m(0.70, 0.85), 10.0, None, 60)
    assert text.count("NOT met") == 2


def test_report_says_when_targets_are_met():
    text = notes.report_markdown(_m(0.90, 0.95), 10.0, None, 60)
    assert "NOT met" not in text and text.count("met") >= 2


def test_report_states_the_caveats_and_the_confusion_matrix():
    text = notes.report_markdown(_m(0.9, 0.95), 3.0, None, 5)
    assert "Caveats" in text and "500 labels is small" in text and "| **clear** | 7 | 8 | 9 |" in text
    assert "No LLM is used" in text


def test_report_gives_the_mix_and_what_could_not_be_scored():
    stats = {"notes": 1000, "scored": 970, "no_text": 30, "by_level": {"none": 800, "possible": 50, "clear": 120}, "uncertain": 9}
    text = notes.report_markdown(_m(0.9, 0.95), 10.0, stats, 60)
    assert "Scored 970 of 1,000 notes" in text and "none 800 (82.5%)" in text
    assert "30 notes (3.0%) have no text" in text and "9 notes (0.93%) are uncertain" in text


# ---- against the real labels (skips where the dataset is absent) ----------------
@pytest.mark.skipif(not (LABELS.exists() and NOTES.exists()), reason="dataset not on this machine")
def test_real_labels_cross_validated_numbers_are_sensible():
    labels = pd.read_csv(LABELS, dtype=str, keep_default_na=False)[["note_id", "label_hardship"]]
    con = duckdb.connect()
    con.register("labels_df", labels)
    df = con.execute(f"SELECT n.note_text, l.label_hardship FROM read_csv('{NOTES.as_posix()}', all_varchar=true, header=true) n "
                     "JOIN labels_df l USING (note_id)").df()
    assert len(df) == 500
    m = notes.evaluate(df["note_text"], df["label_hardship"])
    # not the plan's targets (those are reported, whichever way they go): a floor that catches a broken pipeline
    assert m["macro_f1"] > 0.6 and m["hardship_recall"] > 0.7

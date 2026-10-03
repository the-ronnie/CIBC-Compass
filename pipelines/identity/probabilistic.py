"""L1-07 — Match pass 2: Splink (Fellegi-Sunter, DuckDB backend) over every identity node.

One model de-duplicates CRM and links cards / lending / CIF records to each other and to CRM.
Pairs scoring >= 0.80 are written to gold.identity_candidates_pass2 with a band: 'auto_link'
(>= 0.95 and given name + DOB fit), 'review' (for a human, L1-09) or 'related' (high score but a
different person — typically a household member; linked, not merged, in L1-08).

Never shown to the model, used only to evaluate it: CRM national_id_hash (two CRM records with the
same hash are the same person) and duplicate_of_crm_id (the organisers' duplicate labels).

Runs in a separate work database (data/splink_work.duckdb) with compass.duckdb attached read-only,
so a long run never holds a write lock on the shared file; results are copied in at the end.

Run: `make splink` (after `make match`); ~10-20 min on a laptop.
"""

from __future__ import annotations

import json
import time

import duckdb
import splink.comparison_level_library as cll
import splink.comparison_library as cl
from splink import DuckDBAPI, Linker, SettingsCreator, block_on

from pipelines.identity import records
from pipelines.ingest.run import DUCKDB_PATH, REPO_ROOT

WORK_DB = REPO_ROOT / "data" / "splink_work.duckdb"
# Regenerated every run (DuckDB's seeded sampling is not bit-identical across threads, so the
# parameters drift in the 4th significant digit); the identity match report (L1-12) snapshots them.
MODEL_PATH = REPO_ROOT / "artifacts" / "identity" / "splink_model.json"
AUTO_LINK, REVIEW_FLOOR = 0.95, 0.80

# Fellegi-Sunter assumes fields are independent; households break that (same surname, postal code
# and landline), so a first run auto-linked spouses, parents and twins (CRM precision 78%). The
# score therefore only links when given name and DOB also fit; levels are Splink gamma values:
# given 4 exact / 3 nickname / 2 jaro-winkler / 1 initial / 0 else; dob 4 exact / 3 swapped / 2 one char /
# 1 same year / 0 else. A different given name that is not a nickname is a different person (twins,
# household members) however high the score: 'related', never merged or queued.
NAME_OK = "gamma_given_name IN (1, 2, 3, 4)"
DOB_OK = "gamma_dob IN (-1, 2, 3, 4)"
BAND_SQL = f"""CASE
    WHEN match_probability >= {AUTO_LINK} AND {NAME_OK} AND {DOB_OK} THEN 'auto_link'
    WHEN match_probability >= {REVIEW_FLOOR} AND {NAME_OK} THEN 'review'
    ELSE 'related' END"""

BLOCKING_RULES = [
    block_on("dob", "substr(family_name, 1, 3)"),
    block_on("family_name", "given_initial", "fsa"),
    block_on("phone_e164"),
    block_on("dob", "given_name"),                       # surname changes
    block_on("substr(phone_pattern, 1, 8)", "family_name"),  # masked card phones (+1587440__35)
]


def _null(sql: str) -> cll.CustomLevel:
    return cll.CustomLevel(sql, "null").configure(is_null_level=True)


def comparisons() -> list:
    given = cl.CustomComparison(
        output_column_name="given_name",
        comparison_levels=[
            _null("given_initial_l IS NULL OR given_initial_r IS NULL"),
            cll.CustomLevel("given_name_l = given_name_r", "exact"),
            cll.CustomLevel("list_has_any(given_groups_l, given_groups_r)", "nickname (BILL ~ WILLIAM)"),
            cll.CustomLevel("jaro_winkler_similarity(given_name_l, given_name_r) >= 0.92", "jaro-winkler >= 0.92"),
            # Deposits and some cards hold initials only. When both sides have a full given name that
            # differs (SANJAY vs SHARI), a shared initial is not evidence: that pair falls to 'else'.
            cll.CustomLevel("given_initial_l = given_initial_r AND (given_name_l IS NULL OR given_name_r IS NULL)",
                            "initial only (one side has no full name)"),
            cll.ElseLevel(),
        ],
    )
    family = cl.JaroWinklerAtThresholds("family_name", [0.92, 0.85]).configure(term_frequency_adjustments=True)
    dob = cl.CustomComparison(
        output_column_name="dob",
        comparison_levels=[
            _null("dob_l IS NULL OR dob_r IS NULL"),
            cll.CustomLevel("dob_l = dob_r", "exact"),
            cll.CustomLevel("day(dob_l) = month(dob_r) AND month(dob_l) = day(dob_r) AND year(dob_l) = year(dob_r)",
                            "day-month swapped"),
            cll.CustomLevel("levenshtein(CAST(dob_l AS VARCHAR), CAST(dob_r AS VARCHAR)) = 1", "one character off"),
            cll.CustomLevel("year(dob_l) = year(dob_r)", "same year"),
            cll.ElseLevel(),
        ],
    )
    phone = cl.CustomComparison(
        output_column_name="phone",
        comparison_levels=[
            _null("phone_pattern_l IS NULL OR phone_pattern_r IS NULL"),
            cll.CustomLevel("phone_e164_l = phone_e164_r", "exact"),
            cll.CustomLevel("phone_pattern_l LIKE phone_pattern_r OR phone_pattern_r LIKE phone_pattern_l",
                            "matches masked pattern"),
            cll.ElseLevel(),
        ],
    )
    postal = cl.CustomComparison(
        output_column_name="postal",
        comparison_levels=[
            _null("postal_code_l IS NULL OR postal_code_r IS NULL"),
            cll.CustomLevel("postal_code_l = postal_code_r", "exact"),
            cll.CustomLevel("fsa_l = fsa_r", "same FSA"),
            cll.ElseLevel(),
        ],
    )
    return [given, family, dob, phone, postal, cl.ExactMatch("email")]


def settings() -> SettingsCreator:
    return SettingsCreator(
        link_type="dedupe_only",
        unique_id_column_name="unique_id",
        blocking_rules_to_generate_predictions=BLOCKING_RULES,
        comparisons=comparisons(),
        retain_matching_columns=True,
        retain_intermediate_calculation_columns=False,
        additional_columns_to_retain=["source_system"],
    )


def train_and_predict(con: duckdb.DuckDBPyConnection, log=print) -> str:
    linker = Linker("id_records", settings(), DuckDBAPI(connection=con))
    t = time.time()
    linker.training.estimate_probability_two_random_records_match(
        [block_on("dob", "family_name", "given_initial")], recall=0.8)
    linker.training.estimate_u_using_random_sampling(max_pairs=5e6, seed=42)  # reproducible model file
    log(f"  u estimated ({time.time() - t:.0f}s)")
    linker.training.estimate_parameters_using_expectation_maximisation(block_on("dob", "substr(family_name, 1, 3)"))
    linker.training.estimate_parameters_using_expectation_maximisation(block_on("family_name", "given_initial", "fsa"))
    # Neither block above can train family_name (it is blocked on); this one can.
    linker.training.estimate_parameters_using_expectation_maximisation(block_on("dob", "given_name"))
    log(f"  m estimated by EM ({time.time() - t:.0f}s)")
    MODEL_PATH.parent.mkdir(parents=True, exist_ok=True)
    MODEL_PATH.write_text(json.dumps(linker.misc.save_model_to_json(), indent=1), encoding="utf-8")
    pred = linker.inference.predict(threshold_match_probability=REVIEW_FLOOR)
    con.execute(f"CREATE OR REPLACE TABLE pred AS SELECT *, {BAND_SQL} AS band FROM {pred.physical_name}")
    log(f"  scored ({time.time() - t:.0f}s)")
    return "pred"


def evaluate(con: duckdb.DuckDBPyConnection) -> dict:
    """Against held-out truth the model never saw."""
    m: dict = {}
    con.execute(
        """CREATE OR REPLACE TEMP TABLE scored AS
           SELECT p.unique_id_l, p.unique_id_r, p.match_probability, p.source_system_l, p.source_system_r,
                  p.band, l.eval_national_id_hash AS nid_l, r.eval_national_id_hash AS nid_r,
                  gl.golden_id AS g1_l, gr.golden_id AS g1_r
           FROM pred p
           JOIN id_records l ON l.unique_id = p.unique_id_l
           JOIN id_records r ON r.unique_id = p.unique_id_r
           LEFT JOIN compass.gold.identity_links gl ON gl.source_system || ':' || gl.source_key = p.unique_id_l
           LEFT JOIN compass.gold.identity_links gr ON gr.source_system || ':' || gr.source_key = p.unique_id_r"""
    )
    m["pairs_by_band"] = dict(con.execute("SELECT band, count(*) FROM scored GROUP BY 1 ORDER BY 1").fetchall())
    # Precision on CRM-CRM pairs where both records carry a national-ID hash (same hash = same person).
    for band in ("auto_link", "review", "related"):
        n, same = con.execute(
            f"""SELECT count(*), count_if(nid_l = nid_r) FROM scored
                WHERE source_system_l = 'crm' AND source_system_r = 'crm' AND nid_l IS NOT NULL AND nid_r IS NOT NULL
                  AND band = '{band}'"""
        ).fetchone()
        m[f"crm_precision_{band}"] = {"pairs_with_both_hashes": n, "same_person_pct": round(100.0 * same / n, 2) if n else None}
    # Recall on labelled duplicates.
    lab, hit95, hit80 = con.execute(
        f"""SELECT count(*), count_if(s.band = 'auto_link'), count_if(s.band IN ('auto_link', 'review'))
            FROM id_records x
            LEFT JOIN scored s ON (s.unique_id_l = x.unique_id AND s.unique_id_r = 'crm:' || x.eval_duplicate_of)
                               OR (s.unique_id_r = x.unique_id AND s.unique_id_l = 'crm:' || x.eval_duplicate_of)
            WHERE x.eval_duplicate_of IS NOT NULL"""
    ).fetchone()
    m["labelled_duplicates"] = {"pairs": lab, "recall_auto_link_pct": round(100.0 * hit95 / lab, 2),
                                "recall_incl_review_pct": round(100.0 * hit80 / lab, 2)}
    # Agreement with pass 1, and what pass 2 adds.
    m["auto_pairs_already_linked_by_pass1_pct"] = con.execute(
        "SELECT round(100.0 * avg((g1_l = g1_r)::INT), 2) FROM scored WHERE band = 'auto_link'").fetchone()[0]
    m["new_auto_links_by_system_pair"] = dict(con.execute(
        f"""SELECT least(source_system_l, source_system_r) || '~' || greatest(source_system_l, source_system_r), count(*)
            FROM scored WHERE band = 'auto_link' AND g1_l IS DISTINCT FROM g1_r GROUP BY 1 ORDER BY 2 DESC""").fetchall())
    return m


def publish(work_db=WORK_DB) -> None:
    con = duckdb.connect(str(DUCKDB_PATH))
    con.execute(f"ATTACH '{work_db.as_posix()}' AS work (READ_ONLY)")
    con.execute(
        f"""CREATE OR REPLACE TABLE gold.identity_candidates_pass2 AS
            SELECT unique_id_l, unique_id_r, source_system_l, source_system_r, match_probability, match_weight, band,
                   * EXCLUDE (unique_id_l, unique_id_r, source_system_l, source_system_r, match_probability, match_weight, band)
            FROM work.pred"""
    )
    con.execute("CREATE OR REPLACE TABLE ops.identity_metrics_pass2 AS SELECT * FROM work.metrics")
    con.close()


def main() -> None:
    started = time.time()
    tmp = REPO_ROOT / "data" / "duckdb_tmp"
    tmp.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(WORK_DB))
    con.execute("SET memory_limit = '4GB'")
    con.execute(f"SET temp_directory = '{tmp.as_posix()}'")
    con.execute("SET preserve_insertion_order = false")
    con.execute(f"ATTACH '{DUCKDB_PATH.as_posix()}' AS compass (READ_ONLY)")
    print(f"records: {records.build(con):,}")
    train_and_predict(con)
    metrics = evaluate(con)
    metrics["seconds"] = round(time.time() - started)
    con.execute("CREATE OR REPLACE TABLE metrics AS SELECT ? AS metrics_json, now() AS run_ts", [json.dumps(metrics)])
    con.close()
    publish()
    print(json.dumps(metrics, indent=1))


if __name__ == "__main__":
    main()

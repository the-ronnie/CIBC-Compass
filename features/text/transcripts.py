"""L3-05 — transcript features: rules on every call, LLM where rules are unsure.

1. Rule tier (features/text/transcript_rules.py) on all 25,000 calls.
2. LLM tier (llm/prompts/transcript_signals_v1.md via llm/gateway.py, PII
   masked first) on the calls the rules flag `needs_llm`, plus the labelled
   evaluation calls so its accuracy is measured. Several calls per request to
   stay inside the free-tier rate limit.
3. Final value per call = LLM result where it ran successfully, else rules.

Writes
    features.text_signals_calls   one row per call per extractor (+ is_final)
    features.text_signals         long format per PROJECT_PLAN §7:
                                  source_id, case_id, crm_customer_id, signal, value,
                                  evidence_ref, prompt_version, recorded_at
Run: python -m features.text.transcripts [--llm-limit N]
"""

from __future__ import annotations

import argparse
import json
import time

import pandas as pd

from features.db import connect
from features.text.transcript_rules import extract

RULES_VERSION = "transcript_rules_v1"


def run_rules(con) -> pd.DataFrame:
    turns = con.execute(
        """
        SELECT transcript_id, contact_id, case_id, crm_customer_id, call_end_ts, turn_index, speaker, start_sec, text,
               sentiment_score
        FROM features.transcript_turns ORDER BY transcript_id, turn_index
        """
    ).fetchdf()
    rows = []
    for tid, g in turns.groupby("transcript_id", sort=False):
        s = extract(g.to_dict("records"))
        first = g.iloc[0]
        rows.append(
            {
                "transcript_id": tid,
                "contact_id": first.contact_id,
                "case_id": first.case_id,
                "crm_customer_id": first.crm_customer_id,
                "recorded_at": first.call_end_ts,
                "extractor": RULES_VERSION,
                "hardship_level": s.hardship_level,
                "hardship_reason": s.hardship_reason,
                "hardship_evidence": json.dumps(s.hardship_evidence),
                "ptp_amount": s.ptp_amount,
                "ptp_date_text": s.ptp_date_text,
                "ptp_intent_strength": s.ptp_intent_strength,
                "ptp_evidence": json.dumps(s.ptp_evidence),
                "dispute_flag": s.dispute_flag,
                "dispute_type": s.dispute_type,
                "dispute_evidence": json.dumps(s.dispute_evidence),
                "complaint_flag": s.complaint_flag,
                "cease_request_flag": s.cease_request_flag,
                "sentiment": s.sentiment,
                "sentiment_evidence": json.dumps(s.sentiment_evidence),
                "needs_llm": s.needs_llm,
            }
        )
    return pd.DataFrame(rows)


def write_long(con) -> int:
    """features.text_signals: one row per (call, signal) for the final extractor."""
    con.execute(
        """
        CREATE OR REPLACE TABLE features.text_signals AS
        WITH f AS (SELECT * FROM features.text_signals_calls WHERE is_final)
        SELECT transcript_id AS source_id, 'transcript' AS source_type, case_id, crm_customer_id,
               NULL::VARCHAR AS golden_id, sig.signal, sig.value, sig.evidence_ref,
               extractor AS prompt_version, recorded_at
        FROM f, LATERAL (VALUES
            ('hardship_level', hardship_level, hardship_evidence),
            ('hardship_reason', hardship_reason, hardship_evidence),
            ('ptp_intent_strength', ptp_intent_strength::VARCHAR, ptp_evidence),
            ('stated_ptp_amount', ptp_amount::VARCHAR, ptp_evidence),
            ('stated_pay_date', ptp_date_text, ptp_evidence),
            ('dispute_flag', dispute_flag::VARCHAR, dispute_evidence),
            ('dispute_type', dispute_type, dispute_evidence),
            ('complaint_flag', complaint_flag::VARCHAR, NULL),
            ('cease_request_flag', cease_request_flag::VARCHAR, NULL),
            ('sentiment_last_call', sentiment, sentiment_evidence)
        ) sig(signal, value, evidence_ref)
        WHERE sig.value IS NOT NULL
        """
    )
    from features.db import _table_exists

    if _table_exists(con, "gold", "crm_golden_id"):  # L1-06
        con.execute(
            "UPDATE features.text_signals t SET golden_id = g.golden_id "
            "FROM gold.crm_golden_id g WHERE g.crm_customer_id = t.crm_customer_id"
        )
    return con.execute("SELECT count(*) FROM features.text_signals").fetchone()[0]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--llm-limit", type=int, default=800, help="max calls in the LLM tier (cached results only)")
    ap.add_argument("--prepare-llm", action="store_true", help="export the LLM targets for the batch job")
    args = ap.parse_args()
    t0 = time.time()
    con = connect()
    rules = run_rules(con)
    print(f"rules: {len(rules):,} calls, {int(rules.needs_llm.sum()):,} flagged for the LLM ({time.time() - t0:.0f}s)")
    frames = [rules.assign(is_final=True)]
    if args.prepare_llm:
        from features.text.transcript_llm import prepare

        print(f"exported {prepare(con, rules, args.llm_limit)} LLM targets; now run "
              "`python -m features.text.transcript_llm` (background), then rerun this")
    if args.llm_limit:
        from features.text.transcript_llm import run_llm

        llm = run_llm(con, rules, limit=args.llm_limit)
        if len(llm):
            # The LLM result is final only where the rules were unsure; on the
            # labelled calls it runs alongside the rules so both can be scored.
            flagged = set(rules.loc[rules.needs_llm, "transcript_id"])
            llm_final = llm.transcript_id.isin(flagged)
            done = set(llm.loc[llm_final, "transcript_id"])
            frames = [rules.assign(is_final=~rules.transcript_id.isin(done)), llm.assign(is_final=llm_final)]
            print(f"LLM tier: {len(llm):,} calls ({time.time() - t0:.0f}s)")
    out = pd.concat(frames, ignore_index=True)
    con.register("ts_df", out)
    con.execute("CREATE OR REPLACE TABLE features.text_signals_calls AS SELECT * FROM ts_df")
    con.unregister("ts_df")
    print(f"features.text_signals: {write_long(con):,} rows ({time.time() - t0:.0f}s)")


if __name__ == "__main__":
    main()

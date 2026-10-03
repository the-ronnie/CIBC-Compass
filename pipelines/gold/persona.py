"""Print the demo persona's facts live from the database, to check docs/demo_script.md before recording.

Run: `make persona` (or `python3 -m pipelines.gold.persona <golden_id> <case_id>`). Employer names in
call turns are shown as [employer], like the app does for roles without direct-PII access.
"""

from __future__ import annotations

import json
import re
import sys

import duckdb

from pipelines.ingest.run import DUCKDB_PATH

GOLDEN_ID, CASE_ID = "G4C977800344", "CS-2026-200285"


def facts(con: duckdb.DuckDBPyConnection, gid: str = GOLDEN_ID, case: str = CASE_ID) -> dict:
    links = con.execute(
        """SELECT source_system, source_key, match_method, evidence->>'linked_by' FROM gold.identity_links
           WHERE golden_id = ? ORDER BY 1, 2""", [gid]).fetchall()
    c = con.execute(
        """SELECT given_name, family_name, date_of_birth, source_system_count, match_method, crm_customer_ids,
                  open_case_ids, hardship_level, hardship_reason, salary_credit_avg_3m, last_salary_credit_date,
                  do_not_contact, do_not_call, consent_call, relationship_count FROM gold.c360_customer WHERE golden_id = ?""",
        [gid]).fetchone()
    case_row = con.execute(
        """SELECT primary_product, current_dpd, total_overdue, promises_total, promises_broken, contacts_last_7d, contact_cap_7d
           FROM gold.collections_cases WHERE case_id = ?""", [case]).fetchone()
    nba = con.execute(
        """SELECT action, action_name, channel, time_slot, programme_id, approver_level, runner_up, runner_up_why,
                  incumbent_nba, action_why FROM gold.nba_recommendations WHERE case_id = ?""", [case]).fetchone()
    radar = con.execute(
        "SELECT hardship_level, hardship_reason, payroll_change_pct, evidence_ids, signal_conflict FROM features.hardship_radar WHERE case_id = ?",
        [case]).fetchone()
    call = next((e for e in (radar[3] if radar else []) if e.startswith("call:")), None)
    turn = None
    if call:
        tid, idx = call[5:].split("#")
        t = con.execute("SELECT call_start_ts, start_sec, text FROM curated.call_transcript_turns WHERE transcript_id = ? AND turn_index = ?",
                        [tid, int(idx)]).fetchone()
        if t:
            text = re.sub(r"\bat [A-Z][A-Za-z]+\b", "at [employer]", t[2])
            turn = {"call": tid, "turn": int(idx), "at": str(t[0]), "second": t[1], "said": text}
    return {
        "golden_id": gid, "case_id": case,
        "identity": [{"system": s, "key": k, "method": m, "linked_by": json.loads(h or "[]")} for s, k, m, h in links],
        "c360": dict(zip(["given_name", "family_name", "date_of_birth", "systems", "match_method", "crm_records", "open_cases",
                          "hardship_level", "hardship_reason", "salary_credit_avg_3m", "last_salary_credit",
                          "do_not_contact", "do_not_call", "consent_call", "relationships"], c)) if c else None,
        "case": dict(zip(["product", "dpd", "overdue", "promises", "broken", "contacts_7d", "cap_7d"], case_row)) if case_row else None,
        "call_turn": turn,
        "payroll_change_pct": radar[2] if radar else None,
        "recommendation": dict(zip(["action", "name", "channel", "slot", "programme", "approver", "runner_up", "runner_up_why",
                                    "incumbent", "why"], nba)) if nba else None,
    }


def main() -> None:
    gid, case = (sys.argv[1], sys.argv[2]) if len(sys.argv) == 3 else (GOLDEN_ID, CASE_ID)
    con = duckdb.connect(str(DUCKDB_PATH), read_only=True)
    print(json.dumps(facts(con, gid, case), indent=1, default=str))
    con.close()


if __name__ == "__main__":
    main()

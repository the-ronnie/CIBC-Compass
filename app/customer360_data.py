"""Data layer for the Customer 360 page — APP-03 (owner: Divyansh). No Streamlit, so it is testable.

One screen for one customer, assembled from what Layer 1 and Layer 4 have built:

  gold.identity_links          every source record (CRM, cards, lending, core banking) that is this person,
                               with how it was linked and how sure we are
  gold.identity_relationships  joint holders, co-borrowers, probable relatives: linked, never merged
  gold.c360_customer           the golden record: one row per person, survivorship done (L1-10): contact rules, consents,
                               status and (for roles that may see them) personal details
  curated.customers            the same from the CRM records themselves: used until gold.c360_customer is built, and
                               for the few CRM details the golden record does not carry (city, segment, push consent...)
  curated.card/loan/deposit    the products they hold
  gold.nba_recommendations     their open cases and what the system recommends
  features.hardship_radar      what they said and what their money shows

Who may open a customer: a person can open a customer only if at least one of that customer's open cases is
in their own queue (agents: assigned to them; team leads: assigned to their team). That check is done here,
in SQL, with the same rule as the queue (masking.scope_sql), and it answers "not available" in the same words
whether the customer does not exist or is simply not theirs, so the search cannot be used to probe for people.

Nothing here selects a protected attribute. Personal details are fetched from a short whitelist and then
masked per role by masking.mask_columns.
"""

from __future__ import annotations

import json
import re
from typing import Mapping

import duckdb
import pandas as pd

from app.masking import mask_columns, scope_sql

GOLDEN_ID = re.compile(r"^G[0-9A-F]{11}$")

# Contact rules and consents: what an agent must check before making contact (POL-COLL-001).
CONTACT_COLUMNS = [
    "consent_call", "consent_call_mobile", "consent_autodialer", "consent_sms", "consent_email", "consent_push",
    "consent_letter", "casl_express_consent_email", "voicemail_permitted", "contact_at_work_permitted",
    "preferred_channel", "preferred_contact_window_start", "preferred_contact_window_end", "preferred_contact_days",
    "permitted_call_start_local", "permitted_call_end_local", "sunday_contact_permitted", "time_zone",
    "preferred_language", "correspondence_language", "national_dncl_flag", "internal_do_not_call_flag",
    "cease_communication_flag", "third_party_authorised_flag", "credit_counselling_agency_flag",
    "power_of_attorney_flag", "legal_representative_flag",
]
STATUS_COLUMNS = [
    "customer_status", "deceased_flag", "bankruptcy_flag", "consumer_proposal_flag", "fraud_victim_flag",
    "vulnerability_flag",  # routing_only in config/protected_columns.yaml: usable for routing, never as a feature
]
# Personal details. Fetched only because the role's masking decides what is shown (agents and team leads see
# them to do their work; every other role gets "[masked]").
PERSONAL_COLUMNS = [
    "first_name", "last_name", "date_of_birth", "primary_phone_e164", "email", "city", "province_code",
    "customer_since_date", "segment", "product_count",
]
PROFILE_COLUMNS = PERSONAL_COLUMNS + STATUS_COLUMNS + CONTACT_COLUMNS

# The golden record (gold.c360_customer, governance/data_contract_c360.yaml) names a few of these differently. A short
# whitelist again: no postal code, no hardship fields, nothing protected. Renamed to the CRM names so one page serves both.
C360_PROFILE = [
    "given_name", "family_name", "date_of_birth", "primary_phone_e164", "email", "province_code",
    "preferred_language", "time_zone", "consent_call", "consent_sms", "consent_email", "consent_letter",
    "consent_autodialer", "do_not_contact", "do_not_call", "permitted_call_start_local", "permitted_call_end_local",
    "third_party_authorised", "deceased_flag", "insolvency_flag", "fraud_victim_flag", "vulnerability_flag",
    "customer_status",
]
C360_RENAME = {
    "given_name": "first_name", "family_name": "last_name",
    "do_not_contact": "cease_communication_flag",  # a written cease request: calls, texts and emails (POL-COLL-001 5.4)
    "do_not_call": "internal_do_not_call_flag",  # internal do-not-call or cease; the national list is not in it (5.3)
    "third_party_authorised": "third_party_authorised_flag",
}
# What the golden record does not carry, taken from the CRM record that won survivorship.
CRM_EXTRA_COLUMNS = [
    "city", "customer_since_date", "segment", "product_count", "consent_push", "consent_call_mobile",
    "voicemail_permitted", "contact_at_work_permitted", "sunday_contact_permitted", "preferred_channel",
    "preferred_contact_window_start", "preferred_contact_window_end", "preferred_contact_days",
    "correspondence_language",
]

LINK_TEXT = {
    "splink:auto_link": "probabilistic match (Splink), above the auto-link threshold",
}

ACCOUNT_SOURCES = {
    "cards": ("card_accounts", "card_account_id", "card",
              ["product_code", "account_status", "credit_limit", "current_balance", "past_due_amount", "dpd",
               "dpd_bucket", "open_date", "hardship_program_flag"]),
    "lending": ("loan_accounts", "loan_id", "loan",
                ["product_type", "total_outstanding", "past_due_amount", "dpd", "dpd_bucket", "next_due_date",
                 "origination_date", "hardship_program_flag"]),
    "core_banking": ("deposit_accounts", "deposit_account_id", "deposit",
                     ["product_type", "account_status", "current_balance", "open_date", "nsf_count_mtd",
                      "overdraft_used", "payroll_deposit_flag"]),
}


def table_exists(con: duckdb.DuckDBPyConnection, schema: str, table: str) -> bool:
    row = con.execute(
        "SELECT count(*) FROM information_schema.tables WHERE table_schema = ? AND table_name = ?",
        [schema, table],
    ).fetchone()
    return bool(row and row[0])


def _columns(con: duckdb.DuckDBPyConnection, schema: str, table: str) -> set[str]:
    return {r[0] for r in con.execute(
        "SELECT column_name FROM information_schema.columns WHERE table_schema = ? AND table_name = ?",
        [schema, table]).fetchall()}


def _json(value, default):
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return default
    if isinstance(value, (dict, list)):
        return value
    try:
        return json.loads(value)
    except (TypeError, ValueError):
        return default


def ready(con: duckdb.DuckDBPyConnection | None) -> bool:
    """True once Layer 1 has published gold.identity_links."""
    return con is not None and table_exists(con, "gold", "identity_links")


# ---------------------------------------------------------------------------
# finding the customer
# ---------------------------------------------------------------------------

def resolve_query(con: duckdb.DuckDBPyConnection, text: str) -> str | None:
    """A golden ID, CRM customer ID, case ID, or a source key ('cards:123' or just '123') -> golden ID.
    None when nothing matches. Does NOT check who may see the customer: call visible_cases() for that."""
    q = (text or "").strip()
    if not q:
        return None
    if GOLDEN_ID.match(q.upper()):
        row = con.execute("SELECT golden_id FROM gold.identity_links WHERE golden_id = ? LIMIT 1", [q.upper()]).fetchone()
        if row:
            return row[0]
    row = con.execute(
        "SELECT golden_id FROM gold.identity_links WHERE source_system = 'crm' AND source_key = ? LIMIT 1", [q]
    ).fetchone()
    if row:
        return row[0]
    if table_exists(con, "gold", "nba_recommendations"):
        cols = _columns(con, "gold", "nba_recommendations")
        if "golden_id" in cols:
            row = con.execute(
                "SELECT golden_id FROM gold.nba_recommendations WHERE case_id = ? AND golden_id IS NOT NULL LIMIT 1", [q]
            ).fetchone()
            if row:
                return row[0]
        row = con.execute(
            "SELECT g.golden_id FROM gold.nba_recommendations n JOIN gold.identity_links g "
            "ON g.source_system = 'crm' AND g.source_key = n.crm_customer_id WHERE n.case_id = ? LIMIT 1", [q]
        ).fetchone()
        if row:
            return row[0]
    if ":" in q:
        system, _, key = q.partition(":")
        row = con.execute(
            "SELECT golden_id FROM gold.identity_links WHERE source_system = ? AND source_key = ? LIMIT 1",
            [system.strip().lower(), key.strip()],
        ).fetchone()
        if row:
            return row[0]
    row = con.execute("SELECT golden_id FROM gold.identity_links WHERE source_key = ? LIMIT 1", [q]).fetchone()
    return row[0] if row else None


def visible_cases(
    con: duckdb.DuckDBPyConnection, golden_id: str, role: str, user: Mapping | None
) -> pd.DataFrame:
    """This customer's open cases that this role/user may see. Empty means: not theirs to open (or no cases)."""
    if not table_exists(con, "gold", "nba_recommendations"):
        return pd.DataFrame()
    cols = _columns(con, "gold", "nba_recommendations")
    cond, params = scope_sql(role, dict(user or {}), "n", available=cols)
    where = [cond] if cond else []
    # the customer: by golden_id when the table carries it, and always by any of their CRM ids
    who = "n.crm_customer_id IN (SELECT source_key FROM gold.identity_links WHERE golden_id = ? AND source_system = 'crm')"
    who_params: list = [golden_id]
    if "golden_id" in cols:
        who = f"(n.golden_id = ? OR {who})"
        who_params = [golden_id, golden_id]
    where.append(who)
    wanted = [c for c in (
        "recommendation_id", "case_id", "crm_customer_id", "assigned_agent_id", "assigned_team", "action", "action_name",
        "channel", "time_slot", "value_cad", "approver_level", "route_to", "reason_summary", "hardship_level",
        "signal_conflict", "primary_product", "current_bucket", "total_overdue",
    ) if c in cols]
    has_log = table_exists(con, "ops", "decision_log") and "recommendation_id" in cols
    log_cols = ", d.decision AS decision, d.user_id AS decided_by" if has_log else ", NULL AS decision, NULL AS decided_by"
    log_join = "LEFT JOIN ops.decision_log d ON d.recommendation_id = n.recommendation_id" if has_log else ""
    sql = (f"SELECT {', '.join('n.' + c for c in wanted)}{log_cols} FROM gold.nba_recommendations n {log_join} "
           f"WHERE {' AND '.join(where)} ORDER BY coalesce(n.value_cad, 0) DESC")
    return con.execute(sql, [*params, *who_params]).df()


# ---------------------------------------------------------------------------
# what we know about them
# ---------------------------------------------------------------------------

def identity(con: duckdb.DuckDBPyConnection, golden_id: str) -> pd.DataFrame:
    """Every source record that is this person, with how it was linked."""
    df = con.execute(
        "SELECT source_system, source_key, match_method, match_probability, evidence, cluster_nodes, link_pass "
        "FROM gold.identity_links WHERE golden_id = ? ORDER BY source_system, source_key", [golden_id]
    ).df()
    if df.empty:
        return df
    ev = df["evidence"].map(lambda v: _json(v, {}))
    df["linked_by"] = ev.map(lambda e: describe_links(e.get("linked_by", [])))
    df["in_crm_extract"] = ev.map(lambda e: e.get("in_crm_extract"))
    df["split_by_validation"] = ev.map(lambda e: bool(e.get("split_by_validation")))
    return df.drop(columns=["evidence"])


def describe_links(linked_by) -> str:
    """['splink:auto_link', 'collections_to_crm:case'] -> readable text."""
    out = []
    for how in linked_by or []:
        how = str(how)
        out.append(LINK_TEXT.get(how) or how.replace("_", " ").replace(":", ": "))
    return "; ".join(out)


def summarise_identity(df: pd.DataFrame) -> dict:
    """Header numbers: how many records, in how many systems, and how sure."""
    if df is None or df.empty:
        return {"records": 0, "systems": 0, "min_probability": None, "methods": {}, "split": False, "single": True}
    linked = df[df["match_method"] != "unlinked"]
    probs = linked["match_probability"].dropna()
    return {
        "records": int(len(df)),
        "systems": int(df["source_system"].nunique()),
        "min_probability": float(probs.min()) if len(probs) else None,
        "methods": df["match_method"].value_counts().to_dict(),
        "split": bool(df["split_by_validation"].any()),
        "single": bool(len(df) == 1),
    }


def confidence_label(summary: dict) -> str:
    """One plain sentence: how sure are we this is one person."""
    if summary["records"] <= 1:
        return "A single record: nothing to link."
    methods = summary["methods"]
    if set(methods) <= {"exact", "unlinked"} and methods.get("probabilistic", 0) == 0:
        return "Linked by exact keys that also agree on date of birth and name."
    p = summary["min_probability"]
    if p is None:
        return "Linked by exact keys and probabilistic matching."
    return f"Includes probabilistic matches; the weakest link has a match probability of {p:.0%}."


def relationships(con: duckdb.DuckDBPyConnection, golden_id: str) -> pd.DataFrame:
    """Other people connected to this customer: linked, never merged. Keys only, no personal details."""
    if not table_exists(con, "gold", "identity_relationships"):
        return pd.DataFrame()
    return con.execute(
        """SELECT relationship, related_source_system, related_source_key,
                  CASE WHEN golden_id_a = ? THEN golden_id_b ELSE golden_id_a END AS other_golden_id, evidence
           FROM gold.identity_relationships WHERE golden_id_a = ? OR golden_id_b = ?
           ORDER BY relationship, related_source_key LIMIT 200""",
        [golden_id, golden_id, golden_id],
    ).df()


def profile(con: duckdb.DuckDBPyConnection, golden_id: str, role: str) -> pd.DataFrame:
    """The customer's contact rules, consents, status and (per role) personal details, masked for the role.
    From the golden record (one row, survivorship done) once Layer 1 has built it for this person; until then
    from the CRM records themselves (a person can have two; the newest comes first)."""
    df = _profile_from_golden(con, golden_id)
    if df is None:
        df = _profile_from_crm(con, golden_id)
    return mask_columns(df, role) if not df.empty else df


def display_name(first, last) -> str:
    """'LIN', 'WEI' -> 'Lin Wei'. Source systems differ in case (the bureau and cards shout), so an all-capitals name is
    shown in title case; a name that already has mixed case is left alone. A masked value stays '[masked]'."""
    parts = []
    for p in (first, last):
        if p is None or (isinstance(p, float) and pd.isna(p)) or not str(p).strip():
            continue
        s = str(p).strip()
        parts.append(s.title() if s.isupper() else s)
    return " ".join(parts)


def crm_record_count(prof: pd.DataFrame) -> int:
    """How many CRM records this person has: the golden record says so, the fallback has one row for each."""
    if prof.empty:
        return 0
    n = prof.iloc[0].get("crm_record_count")
    try:
        return len(prof) if n is None or pd.isna(n) else int(n)
    except (TypeError, ValueError):
        return len(prof)


def _profile_from_golden(con: duckdb.DuckDBPyConnection, golden_id: str) -> pd.DataFrame | None:
    if not table_exists(con, "gold", "c360_customer"):
        return None
    have = _columns(con, "gold", "c360_customer")
    cols = [c for c in C360_PROFILE if c in have]
    if "golden_id" not in have or not cols:
        return None
    survivor = "g.survivor_crm_customer_id" if "survivor_crm_customer_id" in have else "NULL"
    count = "coalesce(len(g.crm_customer_ids), 0)" if "crm_customer_ids" in have else "NULL"
    df = con.execute(
        f"SELECT {survivor} AS crm_customer_id, {count} AS crm_record_count, {', '.join('g.' + c for c in cols)} "
        f"FROM gold.c360_customer g WHERE g.golden_id = ?", [golden_id],
    ).df()
    if df.empty:  # built after the golden record, or not a person it covers: the CRM records still tell us
        return None
    df = df.rename(columns=C360_RENAME)
    key = df.at[0, "crm_customer_id"]
    if key is not None and not pd.isna(key) and table_exists(con, "curated", "customers"):
        crm_have = _columns(con, "curated", "customers")
        extra = [c for c in CRM_EXTRA_COLUMNS if c in crm_have and c not in df.columns]
        if extra:
            row = con.execute(f"SELECT {', '.join(extra)} FROM curated.customers WHERE crm_customer_id = ?", [key]).df()
            if not row.empty:
                for c in extra:
                    df[c] = row.at[0, c]
    df["profile_source"] = "gold.c360_customer"
    return df


def _profile_from_crm(con: duckdb.DuckDBPyConnection, golden_id: str) -> pd.DataFrame:
    if not table_exists(con, "curated", "customers"):
        return pd.DataFrame()
    have = _columns(con, "curated", "customers")
    cols = [c for c in PROFILE_COLUMNS if c in have]
    order = "last_profile_update_ts DESC NULLS LAST" if "last_profile_update_ts" in have else "crm_customer_id"
    df = con.execute(
        f"SELECT c.crm_customer_id, {', '.join('c.' + c for c in cols)} FROM curated.customers c "
        f"WHERE c.crm_customer_id IN (SELECT source_key FROM gold.identity_links WHERE golden_id = ? AND source_system = 'crm') "
        f"ORDER BY {order}", [golden_id],
    ).df()
    df["profile_source"] = "curated.customers"
    return df


def accounts(con: duckdb.DuckDBPyConnection, golden_id: str) -> pd.DataFrame:
    """The products they hold, one row each, across cards, lending and deposits."""
    keys = con.execute(
        "SELECT source_system, source_key FROM gold.identity_links WHERE golden_id = ? "
        "AND source_system IN ('cards', 'lending', 'core_banking')", [golden_id]).fetchall()
    frames = []
    for system, (table, id_col, kind, wanted) in ACCOUNT_SOURCES.items():
        mine = [k for s, k in keys if s == system]
        if not mine or not table_exists(con, "curated", table):
            continue
        have = _columns(con, "curated", table)
        if "std_source_customer_key" not in have or id_col not in have:
            continue
        cols = [c for c in wanted if c in have]
        marks = ", ".join("?" for _ in mine)
        df = con.execute(
            f"SELECT '{kind}' AS kind, {id_col} AS account_id, {', '.join(cols)} FROM curated.{table} "
            f"WHERE std_source_customer_key IN ({marks})", mine).df()
        frames.append(df)
    return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()


def hardship(con: duckdb.DuckDBPyConnection, case_ids: list[str]) -> pd.DataFrame:
    """The hardship radar for these cases: what they said, what their money shows, the evidence ids."""
    if not case_ids or not table_exists(con, "features", "hardship_radar"):
        return pd.DataFrame()
    marks = ", ".join("?" for _ in case_ids)
    return con.execute(
        f"SELECT case_id, hardship_level, text_level, income_level, hardship_reason, conflict_type, "
        f"coalesce(signal_conflict, false) AS signal_conflict, evidence_ids, payroll_change_pct, "
        f"deposit_payroll_change_pct, payroll_missed, ei_deposit FROM features.hardship_radar "
        f"WHERE case_id IN ({marks})", case_ids).df()


def contact_rules(profile_row: Mapping) -> list[str]:
    """Plain-English do's and don'ts from the contact columns, strictest first."""
    def on(name):
        v = profile_row.get(name)
        return v is True or str(v).lower() == "true"

    def off(name):
        v = profile_row.get(name)
        return v is False or str(v).lower() == "false"

    out = []
    if on("cease_communication_flag"):
        out.append("STOP calls, texts and emails: the customer made a written cease-communication request. "
                   "Required letters and statements continue.")
    if on("deceased_flag"):
        out.append("STOP: the customer is recorded as deceased.")
    if on("insolvency_flag") or on("bankruptcy_flag") or on("consumer_proposal_flag"):
        out.append("STOP: bankruptcy or consumer proposal on file; all collection contact stops (stay of proceedings).")
    if on("legal_representative_flag") or on("credit_counselling_agency_flag") or on("third_party_authorised_flag"):
        out.append("Contact goes through the customer's representative, not the customer.")
    if on("internal_do_not_call_flag") and not on("cease_communication_flag"):
        out.append("Do not call: internal do-not-call.")
    if off("consent_call"):
        out.append("No consent to be called.")
    if off("consent_sms"):
        out.append("No consent to be texted.")
    if off("consent_email"):
        out.append("No consent to be emailed.")
    if on("vulnerability_flag"):
        out.append("Flagged as potentially vulnerable: a vulnerable-customer certified agent should make contact.")
    return out

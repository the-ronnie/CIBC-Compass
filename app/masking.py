"""Role-based PII masking and row scoping — APP-08 (owner: Divyansh).

One place that decides what a role may see. Driven entirely by config:
    config/roles.yaml              what each role may see (flags + row scope)
    config/protected_columns.yaml  which columns are protected / proxy / PII

Pure pandas, no Streamlit import, so pages, tests and Layer 2 (answer rows
before they are shown) can all call `protect()`.

Policy:
    protected attributes  DROPPED from the frame unless the role has
                          `sees_protected_attributes` (auditor only, for the
                          fairness check) — other roles never learn the
                          column exists.
    direct PII            replaced with "[masked]" unless `sees_direct_pii`.
    proxies               quasi-identifiers (age, postcode, FSA, employer...):
                          treated like direct PII.
    row scope             `own_cases` -> rows where the agent column equals the
                          user's agent_id; `team_cases` -> team column equals
                          the user's team_id; `portfolio` -> no row filter.

Fails closed: an unknown role or scope raises; a missing scope column or a
missing user id returns zero rows rather than everything.

Matching is by column name (any table), because gold tables carry the same
column names as the raw ones. Columns the YAML doesn't list but whose names
look like PII (email, phone, dob, address, postal, fsa, and the usual name
columns) are masked too — a safety net until the C360 data contract tags
sensitivity itself. That errs towards over-masking, never leaking.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import pandas as pd
import yaml

REPO_ROOT = Path(__file__).resolve().parents[1]
MASK = "[masked]"

PROTECTED = "protected_attribute"
PII = "direct_pii"
PROXY = "proxy"
_STRICTNESS = {PROTECTED: 3, PII: 2, PROXY: 1}

# "given" / "surname": side-by-side name columns in gold.identity_review_queue (left_given_name, right_surname).
_HEURISTIC_TOKENS = {"email", "phone", "dob", "birthdate", "address", "postal", "fsa", "given", "surname"}
_HEURISTIC_NAME_COLUMNS = {
    "full_name",
    "first_name",
    "last_name",
    "middle_name",
    "preferred_name",
    "customer_name",
    "holder_name",
    "borrower_name",
    "cardholder_name",
}


def _read_yaml(name: str) -> dict:
    with open(REPO_ROOT / "config" / name, encoding="utf-8") as f:
        return yaml.safe_load(f)


@lru_cache(maxsize=1)
def _classification() -> dict[str, str]:
    """column name -> strictest sensitivity level across every table."""
    cfg = _read_yaml("protected_columns.yaml")
    levels = {"protected_attributes": PROTECTED, "direct_pii": PII, "proxies": PROXY}
    out: dict[str, str] = {}
    for key, level in levels.items():
        for entry in cfg.get(key, []):
            col = entry["column"]
            if col not in out or _STRICTNESS[level] > _STRICTNESS[out[col]]:
                out[col] = level
    return out


def sensitivity_of(column: str) -> str | None:
    """'protected_attribute' | 'direct_pii' | 'proxy' | None for a column name."""
    level = _classification().get(column)
    if level:
        return level
    lowered = column.lower()
    if lowered in _HEURISTIC_NAME_COLUMNS or _HEURISTIC_TOKENS & set(lowered.split("_")):
        return PII
    return None


def role_config(role: str) -> dict:
    roles = _read_yaml("roles.yaml")["roles"]
    if role not in roles:
        raise ValueError(f"unknown role {role!r}; expected one of {sorted(roles)}")
    return roles[role]


def scope_rows(
    df: pd.DataFrame,
    role: str,
    user: dict | None,
    agent_col: str = "assigned_agent_id",
    team_col: str = "assigned_team",
) -> pd.DataFrame:
    """Keep only the rows this role/user may see (see module docstring)."""
    scope = role_config(role)["scope"]
    if scope == "portfolio":
        return df.copy()
    if scope == "own_cases":
        col, key = agent_col, (user or {}).get("agent_id")
    elif scope == "team_cases":
        col, key = team_col, (user or {}).get("team_id")
    else:
        raise ValueError(f"unknown scope {scope!r} for role {role!r}")
    if col not in df.columns or not key:
        return df.iloc[0:0].copy()
    return df[df[col].astype(str) == str(key)].copy()


def scope_sql(
    role: str,
    user: dict | None,
    alias: str = "n",
    agent_col: str = "assigned_agent_id",
    team_col: str = "assigned_team",
    available: set[str] | None = None,
) -> tuple[str, list]:
    """The same rule as scope_rows, as a SQL condition: (condition, params). Used to fetch only the rows a
    person may see instead of loading the whole table and filtering in pandas. It narrows what is loaded and
    never replaces protect(), which pages still apply to whatever they show. Fails closed like scope_rows:
    no identity, or a table without the scope column, gives 'false'. Portfolio roles get '' (no condition)."""
    scope = role_config(role)["scope"]
    if scope == "portfolio":
        return "", []
    if scope == "own_cases":
        col, key = agent_col, (user or {}).get("agent_id")
    elif scope == "team_cases":
        col, key = team_col, (user or {}).get("team_id")
    else:
        raise ValueError(f"unknown scope {scope!r} for role {role!r}")
    if not key or (available is not None and col not in available):
        return "false", []
    return f"{alias}.{col} = ?", [str(key)]


def mask_columns(df: pd.DataFrame, role: str) -> pd.DataFrame:
    """Drop protected attributes and mask PII / proxies per the role's flags."""
    cfg = role_config(role)
    out = df.copy()
    drop = []
    for col in out.columns:
        level = sensitivity_of(col)
        if level == PROTECTED:
            if not cfg["sees_protected_attributes"]:
                drop.append(col)
        elif level in (PII, PROXY):
            if not cfg["sees_direct_pii"]:
                out[col] = MASK
    return out.drop(columns=drop)


def protect(df: pd.DataFrame, role: str, user: dict | None = None, **scope_kwargs) -> pd.DataFrame:
    """Row scope first, then column masking. Use this on every frame a page
    or a Layer 2 answer is about to show."""
    return mask_columns(scope_rows(df, role, user, **scope_kwargs), role)

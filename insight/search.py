"""Customer search over notes and call transcripts, scoped to ONE case / customer — L2-09.

`find_case_context(case_ref)` returns the most recent recorded call (turn-level text, already
PII-redacted in the source and masked again by the gateway) plus recent agent notes, with the
ids to cite (`transcript 5010384`, `note N-...`). Scope check: roles with `own_cases` / `team_cases`
scope only get cases assigned to them / their team (`config/roles.yaml`); others are portfolio.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

import yaml

from insight.store import RELEASE_DIR, REPO_ROOT

CASE_ID = re.compile(r"\bCS-\d{4}-\d{5,7}\b", re.I)


@dataclass
class CaseContext:
    case_id: str
    found: bool = False
    transcript_id: str = ""
    call_start: str = ""
    turns: list[dict] = field(default_factory=list)
    notes: list[dict] = field(default_factory=list)
    refusal: str = ""
    sources: list[str] = field(default_factory=list)


def extract_case_id(text: str) -> str | None:
    m = CASE_ID.search(text or "")
    return m.group(0).upper() if m else None


def _scope(role: str) -> str:
    roles = yaml.safe_load((REPO_ROOT / "config" / "roles.yaml").read_text())["roles"]
    return roles[role]["scope"]


def find_case_context(con, case_id: str, role: str, user: dict | None = None, n_notes: int = 5) -> CaseContext:
    ctx = CaseContext(case_id=case_id)
    row = con.execute(
        "SELECT assigned_agent_id, assigned_team FROM collections_cases WHERE case_id = ?", [case_id]
    ).fetchone()
    if row is None:
        ctx.refusal = f"Case {case_id} was not found."
        return ctx
    scope = _scope(role)
    user = user or {}
    if scope == "own_cases" and row[0] != user.get("agent_id"):
        ctx.refusal = "This case is not assigned to you; agents can only open their own cases."
        return ctx
    if scope == "team_cases" and row[1] != user.get("team_id"):
        ctx.refusal = "This case belongs to another team."
        return ctx

    t = con.execute(
        "SELECT transcript_id, call_start_ts, file_path FROM call_transcripts WHERE case_id = ? "
        "ORDER BY call_start_ts DESC LIMIT 1", [case_id]
    ).fetchone()
    if t:
        path = RELEASE_DIR / "files" / t[2]
        data = json.loads(path.read_text(encoding="utf-8"))
        ctx.transcript_id = str(t[0])
        ctx.call_start = str(t[1])
        ctx.turns = [{"turn": x["turn_index"], "speaker": x["speaker"], "text": x["text"]} for x in data["turns"]]
        ctx.sources.append(f"transcript {t[0]}")
    notes = con.execute(
        "SELECT note_id, note_ts, note_text FROM agent_notes WHERE case_id = ? ORDER BY note_ts DESC LIMIT ?",
        [case_id, n_notes],
    ).fetchall() if "case_id" in [r[0] for r in con.execute("describe agent_notes").fetchall()] else []
    ctx.notes = [{"note_id": n[0], "ts": str(n[1]), "text": n[2]} for n in notes]
    ctx.sources += [f"note {n['note_id']}" for n in ctx.notes[:2]]
    ctx.found = bool(ctx.turns or ctx.notes)
    if not ctx.found:
        ctx.refusal = f"No recorded call or notes were found for case {case_id}."
    return ctx

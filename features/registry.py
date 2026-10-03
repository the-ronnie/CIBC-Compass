"""Feature registry loader — L3-02.

`load_registry()` reads features/registry.yaml and refuses it if any feature
group reads a column that must never drive a decision:

  * a protected attribute or a blocked proxy (config/protected_columns.yaml), or
  * a routing-only column (same file, `routing_only`): allowed in rules and
    routing (e.g. vulnerable-customer queue), never as a model feature.

It also refuses a feature whose *name* is a protected/proxy column name, so a
protected value can't sneak in under its own name through a different source.
Every consumer (materialise, train, score, the Trust page catalogue) goes
through this loader, so the check can't be skipped.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parents[1]
REGISTRY_PATH = REPO_ROOT / "features" / "registry.yaml"
PROTECTED_PATH = REPO_ROOT / "config" / "protected_columns.yaml"


class ProtectedFeatureError(ValueError):
    """A feature group reads a protected attribute, proxy or routing-only column."""


@dataclass
class Feature:
    name: str
    dtype: str
    description: str
    reason: str
    group: str


@dataclass
class FeatureGroup:
    name: str
    entity: str
    sql: str
    owner: str
    logic_version: int
    freshness: str
    type: str
    sources: list[str]
    features: list[Feature] = field(default_factory=list)

    def sql_text(self) -> str:
        return (REPO_ROOT / self.sql).read_text(encoding="utf-8")


def blocked_columns(protected_path: Path = PROTECTED_PATH) -> dict[str, str]:
    """{'table.column': why} for everything a model feature may not read."""
    cfg = yaml.safe_load(protected_path.read_text(encoding="utf-8"))
    blocked: dict[str, str] = {}
    for key, why in (
        ("protected_attributes", "protected attribute"),
        ("proxies", "proxy for a protected attribute"),
        ("routing_only", "routing-only (rules may use it, models may not)"),
    ):
        for entry in cfg.get(key) or []:
            blocked[f"{entry['table']}.{entry['column']}"] = why
    return blocked


def validate(groups: list[FeatureGroup], blocked: dict[str, str]) -> None:
    blocked_names = {col.split(".", 1)[1] for col in blocked}
    problems = []
    for g in groups:
        for src in g.sources:
            if src in blocked:
                problems.append(f"group '{g.name}' reads {src} — {blocked[src]}")
        for f in g.features:
            if f.name in blocked_names:
                problems.append(f"feature '{f.name}' in group '{g.name}' has the name of a blocked column")
    if problems:
        raise ProtectedFeatureError("feature registry refused:\n  " + "\n  ".join(problems))


def load_registry(
    registry_path: Path = REGISTRY_PATH, protected_path: Path = PROTECTED_PATH
) -> list[FeatureGroup]:
    raw = yaml.safe_load(Path(registry_path).read_text(encoding="utf-8"))
    groups = []
    for g in raw["groups"]:
        group = FeatureGroup(
            name=g["name"],
            entity=g["entity"],
            sql=g["sql"],
            owner=g["owner"],
            logic_version=int(g["logic_version"]),
            freshness=str(g["freshness"]),
            type=g["type"],
            sources=list(g["sources"]),
        )
        group.features = [
            Feature(
                name=f["name"],
                dtype=f["dtype"],
                description=f.get("description", ""),
                reason=f.get("reason", f["name"]),
                group=g["name"],
            )
            for f in g["features"]
        ]
        groups.append(group)
    validate(groups, blocked_columns(protected_path))
    return groups


def all_features(groups: list[FeatureGroup] | None = None) -> list[Feature]:
    return [f for g in (groups or load_registry()) for f in g.features]


def catalogue_rows(groups: list[FeatureGroup] | None = None) -> list[dict]:
    """Rows for the Trust page feature catalogue (L3-10)."""
    rows = []
    for g in groups or load_registry():
        for f in g.features:
            rows.append(
                {
                    "feature": f.name,
                    "group": g.name,
                    "type": g.type,
                    "description": f.description,
                    "sources": ", ".join(sorted({s.split(".")[0] for s in g.sources})),
                    "logic_version": g.logic_version,
                    "freshness": g.freshness,
                    "owner": g.owner,
                }
            )
    return rows

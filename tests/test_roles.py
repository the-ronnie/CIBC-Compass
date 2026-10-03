"""Unit tests for config/roles.yaml — APP-01.

Pure config-shape checks: every role is internally consistent and every page
referenced by a role actually exists under app/pages/. No Streamlit runtime
involved (that's covered by the manual `make app` smoke test).
"""
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parents[1]


def _load_roles():
    return yaml.safe_load((REPO_ROOT / "config" / "roles.yaml").read_text())


def test_five_app_personas_defined():
    roles = _load_roles()["roles"]
    assert set(roles) == {"agent", "team_lead", "analyst", "data_scientist", "auditor"}


def test_every_role_has_required_fields():
    roles = _load_roles()["roles"]
    required = {
        "label",
        "description",
        "app_pages",
        "allowed_schemas",
        "scope",
        "sees_direct_pii",
        "sees_protected_attributes",
        "can_approve_up_to",
    }
    for name, cfg in roles.items():
        missing = required - cfg.keys()
        assert not missing, f"{name} is missing {missing}"


def test_only_auditor_sees_protected_attributes():
    roles = _load_roles()["roles"]
    for name, cfg in roles.items():
        expected = name == "auditor"
        assert cfg["sees_protected_attributes"] == expected, name


def test_approver_levels_match_hardship_programs_values():
    # hardship_programs.approver_level in the released data takes exactly
    # these three values (see P0-06 / config/protected_columns.yaml header).
    data = _load_roles()
    assert data["approver_levels"] == ["agent", "hardship_specialist", "team_lead"]


def test_every_referenced_page_exists_under_app_pages_dir():
    roles = _load_roles()["roles"]
    pages_dir = REPO_ROOT / "app" / "pages"
    existing = {p.stem.split("_", 1)[1] if "_" in p.stem else p.stem for p in pages_dir.glob("*.py")}
    # strip the leading "N_" Streamlit ordering prefix, normalise underscores
    existing = {name.replace("_", "") for name in existing}

    referenced = {page for cfg in roles.values() for page in cfg["app_pages"] if page != "Home"}
    missing = {page for page in referenced if page.replace("_", "") not in existing}
    assert not missing, f"roles.yaml references pages with no file under app/pages/: {missing}"

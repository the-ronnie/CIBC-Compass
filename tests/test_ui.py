"""Unit tests for app/ui.py — the page registry, navigation rules and theme that every page shares (APP-01).

The registry is what the sidebar and the Overview cards are drawn from, so it must agree with the page files
on disk and with config/roles.yaml: a page missing from it would vanish from the navigation, and a wrong
access rule would show a link that ends in "not available".
"""
import re
import sys
from pathlib import Path

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "app"))

import ui  # noqa: E402

ROLES = yaml.safe_load((REPO_ROOT / "config" / "roles.yaml").read_text(encoding="utf-8"))["roles"]


def test_every_registered_page_exists_and_every_page_file_is_registered():
    for p in ui.PAGES:
        assert (REPO_ROOT / "app" / p.path).is_file(), p.path
    on_disk = {f.name for f in (REPO_ROOT / "app" / "pages").glob("*.py")}
    assert on_disk == {Path(p.path).name for p in ui.PAGES if p.key != "Home"}


def test_every_page_named_in_roles_yaml_is_in_the_registry():
    named = {page for cfg in ROLES.values() for page in cfg["app_pages"]}
    assert named <= {p.key for p in ui.PAGES}


def test_every_page_sits_in_a_sidebar_section_and_explains_itself():
    for p in ui.PAGES:
        if p.key == "Home":
            assert p.section is None
            continue
        assert p.section in ui.SECTIONS, p.key
        assert p.purpose.endswith(".") and len(p.can_do) >= 2 and p.cta, p.key
        assert p.icon.startswith(":material/") and p.icon.endswith(":"), p.key


def test_page_for_file_finds_a_page_by_its_script():
    assert ui.page_for_file(str(REPO_ROOT / "app" / "pages" / "3_Case_Queue.py")).key == "CaseQueue"
    assert ui.page_for_file("Home.py").key == "Home"
    assert ui.page_for_file("unknown.py") is None and ui.page_for_file(None) is None


@pytest.mark.parametrize("role", list(ROLES))
def test_access_follows_roles_yaml(role):
    for p in ui.PAGES:
        expected = p.key == "Home" or p.key in ROLES[role]["app_pages"]
        assert ui.allowed(p.key, role, ROLES) is expected, (role, p.key)


def test_roles_with_access_lists_role_labels():
    assert ui.roles_with_access("Reviews", ROLES) == ["Team lead", "Auditor / model risk"]
    assert ui.roles_with_access("Trust", ROLES) == ["Data scientist", "Auditor / model risk"]


def test_who_label():
    tl = {"agent_id": "AG-5222", "team_id": "CGY-LATE-3"}
    assert ui.who_label("team_lead", ROLES, tl) == "Team lead · AG-5222 · CGY-LATE-3"
    assert ui.who_label("auditor", ROLES, {"agent_id": None}) == "Auditor / model risk · whole portfolio"
    assert ui.who_label("agent", ROLES, {}) == "Collections agent"


def test_the_theme_file_and_the_stylesheet_use_the_same_colours():
    config = (REPO_ROOT / ".streamlit" / "config.toml").read_text(encoding="utf-8")
    primary = re.search(r'primaryColor\s*=\s*"(#[0-9A-Fa-f]{6})"', config).group(1)
    assert f"--cc-red: {primary}" in ui.CSS
    assert "showSidebarNavigation = false" in config  # the sidebar is drawn by app/ui.py
    assert '[data-testid="stSidebarNav"] { display: none; }' in ui.CSS  # and stays so if the config is not read

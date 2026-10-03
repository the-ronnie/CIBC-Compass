"""Phase 0 smoke test: config loads and the repo skeleton is in place.

Real pipeline/contract/SQL-guard tests get added in tests/ as each layer lands;
this just keeps `make check` green on a fresh clone before any of that exists.
"""
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parents[1]


def test_settings_yaml_loads():
    settings = yaml.safe_load((REPO_ROOT / "config" / "settings.yaml").read_text(encoding="utf-8"))
    assert "identity_match" in settings
    assert settings["identity_match"]["probabilistic_threshold"] == 0.95


def test_skeleton_dirs_exist():
    for d in ["pipelines", "insight", "features", "decisioning", "app", "governance", "benchmark", "docs"]:
        assert (REPO_ROOT / d).is_dir(), f"missing {d}/"

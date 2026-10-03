"""Smoke test for the pinned scientific stack.

An unpinned numpy once floated to 2.4.x, where `import shap` fails outright
-- which would only have surfaced when someone first reached the SHAP
explanations (L4-05). Importing every pinned library and running one tiny
LightGBM + SHAP fit here makes `make check` catch that on day one.
"""
import importlib

import pytest

PINNED = [
    "duckdb", "pandas", "pyarrow", "yaml", "sklearn", "lightgbm", "shap",
    "splink", "sqlglot", "streamlit", "anthropic", "phonenumbers", "requests", "matplotlib",
]


@pytest.mark.parametrize("module", PINNED)
def test_pinned_library_imports(module):
    importlib.import_module(module)


def test_lightgbm_plus_shap_roundtrip():
    import lightgbm as lgb
    import numpy as np
    import shap

    rng = np.random.default_rng(0)
    X = rng.random((200, 4))
    y = (X[:, 0] + X[:, 1] > 1).astype(int)
    model = lgb.LGBMClassifier(n_estimators=10, verbose=-1).fit(X, y)
    values = shap.TreeExplainer(model).shap_values(X[:3])
    assert np.asarray(values).shape[-1] == 4  # one attribution per feature

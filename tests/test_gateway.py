"""Unit tests for llm/gateway.py — P0-05.

None of these call a real LLM: `_call_anthropic` is monkeypatched so `make
check` stays fast, free, and runnable without an API key. A live smoke test
(a real call that logs a row against a real key) is a manual, one-off check —
see the README's "verify the gateway" section.
"""
import importlib

import duckdb

import pytest


@pytest.fixture
def gateway(monkeypatch, tmp_path):
    """A gateway module reloaded against an isolated DuckDB file and a fake
    (but present) API key, with the real provider call swapped for a stub.

    LLM_PROVIDER is pinned explicitly (not left to whatever the developer's
    own .env says) so these tests are hermetic regardless of which real
    provider/key is configured locally."""
    db_path = tmp_path / "test_compass.duckdb"
    monkeypatch.setenv("DUCKDB_PATH", str(db_path))
    monkeypatch.setenv("LLM_API_KEY", "test-key-not-real")
    monkeypatch.setenv("LLM_BUDGET_CAP_USD", "20.00")
    monkeypatch.setenv("LLM_PROVIDER", "anthropic")

    import llm.gateway as gw_module

    importlib.reload(gw_module)  # pick up the monkeypatched env vars
    monkeypatch.setattr(
        gw_module,
        "_call_anthropic",
        lambda model, system, user_content, max_tokens: ("mocked response", 10, 5),
    )
    return gw_module


def test_mask_pii_redacts_email_and_phone():
    import llm.gateway as gw

    masked = gw.mask_pii("Contact Jane at jane.doe@example.com or 416-555-0199.")
    assert "jane.doe@example.com" not in masked
    assert "416-555-0199" not in masked
    assert "[EMAIL]" in masked
    assert "[PHONE]" in masked


def test_mask_pii_is_a_noop_on_empty_text():
    import llm.gateway as gw

    assert gw.mask_pii("") == ""
    assert gw.mask_pii(None) is None


def test_call_logs_a_row_to_ops_llm_calls(gateway):
    result = gateway.call(
        purpose="test_purpose",
        prompt_name="test_prompt",
        version="v1",
        inputs={"note": "call jane.doe@example.com about her account"},
        model_tier="light",
    )
    assert result["text"] == "mocked response"
    assert result["tokens_in"] == 10
    assert result["tokens_out"] == 5

    con = gateway._connect()
    rows = con.execute(
        "SELECT purpose, prompt_name, prompt_version, model FROM ops.llm_calls"
    ).fetchall()
    con.close()

    assert len(rows) == 1
    assert rows[0] == ("test_purpose", "test_prompt", "v1", gateway.LLM_MODEL_LIGHT)


def test_call_masks_pii_before_it_reaches_the_provider(gateway, monkeypatch):
    captured = {}

    def fake_call(model, system, user_content, max_tokens):
        captured["user_content"] = user_content
        return "ok", 1, 1

    monkeypatch.setattr(gateway, "_call_anthropic", fake_call)
    gateway.call(
        purpose="p",
        prompt_name="n",
        version="v1",
        inputs={"note": "reach jane.doe@example.com"},
        model_tier="light",
    )
    assert "jane.doe@example.com" not in captured["user_content"]


def test_call_without_api_key_raises(monkeypatch, tmp_path):
    monkeypatch.setenv("DUCKDB_PATH", str(tmp_path / "x.duckdb"))
    monkeypatch.setenv("LLM_API_KEY", "")
    monkeypatch.setenv("LLM_PROVIDER", "anthropic")
    import llm.gateway as gw_module

    importlib.reload(gw_module)
    with pytest.raises(RuntimeError, match="LLM_API_KEY"):
        gw_module.call(purpose="p", prompt_name="n", version="v1", inputs={})


def test_call_routes_to_gemini_when_configured(monkeypatch, tmp_path):
    monkeypatch.setenv("DUCKDB_PATH", str(tmp_path / "gemini.duckdb"))
    monkeypatch.setenv("LLM_API_KEY", "test-key-not-real")
    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    monkeypatch.delenv("LLM_MODEL_FRONTIER", raising=False)
    monkeypatch.delenv("LLM_MODEL_LIGHT", raising=False)
    monkeypatch.delenv("LLM_MODEL", raising=False)
    # reload() re-runs load_dotenv(); keep a developer's local .env from leaking into this test
    monkeypatch.setattr("dotenv.load_dotenv", lambda *a, **k: False)

    import llm.gateway as gw_module

    importlib.reload(gw_module)
    assert gw_module.LLM_MODEL_LIGHT == "gemini-flash-latest"  # provider default, no .env override

    monkeypatch.setattr(
        gw_module,
        "_call_gemini",
        lambda model, system, user_content, max_tokens: ("gemini says hi", 7, 3),
    )
    result = gw_module.call(purpose="p", prompt_name="n", version="v1", inputs={}, model_tier="light")
    assert result["text"] == "gemini says hi"
    assert result["model"] == "gemini-flash-latest"


def test_budget_cap_blocks_further_calls(gateway, monkeypatch):
    monkeypatch.setenv("LLM_BUDGET_CAP_USD", "0.0000001")
    import llm.gateway as gw_module

    importlib.reload(gw_module)
    monkeypatch.setattr(
        gw_module,
        "_call_anthropic",
        lambda model, system, user_content, max_tokens: ("x", 10, 5),
    )

    gw_module.call(purpose="p", prompt_name="n", version="v1", inputs={}, model_tier="light")
    with pytest.raises(gw_module.BudgetExceeded):
        gw_module.call(purpose="p", prompt_name="n", version="v1", inputs={}, model_tier="light")


def test_relative_duckdb_path_resolves_against_repo_root_not_cwd(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)  # a cwd that is nowhere near the repo
    monkeypatch.setenv("DUCKDB_PATH", "data/compass.duckdb")
    import llm.gateway as gw_module

    importlib.reload(gw_module)
    assert gw_module.DUCKDB_PATH == str(gw_module.REPO_ROOT / "data" / "compass.duckdb")


def test_gateway_waits_on_the_windows_style_lock_message(gateway, monkeypatch):
    real, calls = duckdb.connect, []

    def flaky(*a, **k):
        calls.append(1)
        if len(calls) < 3:
            raise duckdb.IOException("IO Error: File is already open in " + chr(10) + "C:/Python311/python.exe (PID 24552)")
        return real(*a, **k)

    monkeypatch.setattr(gateway.duckdb, "connect", flaky)
    monkeypatch.setattr(gateway.time, "sleep", lambda s: None)
    con = gateway._connect()
    con.close()
    assert len(calls) == 3


def test_gemini_usage_counts_thinking_tokens_as_output(gateway, monkeypatch):
    """Gemini 3 bills hidden thinking tokens as output; leaving them out understates cost and tokens."""
    class FakeResponse:
        status_code = 200
        text = ""

        def json(self):
            return {
                "candidates": [{"content": {"parts": [{"text": "OK"}]}, "finishReason": "STOP"}],
                "usageMetadata": {"promptTokenCount": 5, "candidatesTokenCount": 1, "thoughtsTokenCount": 89},
            }

    import requests

    monkeypatch.setattr(requests, "post", lambda *a, **k: FakeResponse())
    monkeypatch.setattr(gateway, "LLM_API_KEY", "test-key-not-real")
    text, tokens_in, tokens_out = gateway._call_gemini("gemini-flash-latest", "", "hello", 1024)
    assert (text, tokens_in, tokens_out) == ("OK", 5, 90)

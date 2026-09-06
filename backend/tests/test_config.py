from selectai.config import Settings

def test_defaults():
    s = Settings(_env_file=None)
    assert (s.row_cap, s.preview_rows) == (1000, 50)
    assert (s.normal_timeout_s, s.approved_timeout_s) == (30, 300)
    assert s.default_scan_limit == 5_000_000
    assert (s.result_cache_ttl_s, s.retention_days) == (14_400, 30)
    assert s.agent_effort == "medium"
    assert s.openrouter_base_url == "https://openrouter.ai/api"
    assert s.agent_max_model_calls == 25

def test_env_override(monkeypatch):
    monkeypatch.setenv("AGENT_EFFORT", "high")
    assert Settings(_env_file=None).agent_effort == "high"

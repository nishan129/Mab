from tests.load.phase7_safety import staging_url
import pytest


def test_staging_guard_accepts_only_explicit_allowlisted_staging_hosts():
    env = {
        "PHASE7_TARGET_ENV": "staging",
        "PHASE7_STAGING_CONFIRM": "ONLY-STAGING",
        "STAGING_ALLOWED_HOSTS": "api.staging.example.test, ws.staging.example.test",
    }
    assert staging_url("https://api.staging.example.test", "api", "https", env) == "https://api.staging.example.test"
    assert staging_url("wss://ws.staging.example.test", "ws", "wss", env) == "wss://ws.staging.example.test"


@pytest.mark.parametrize("raw,env", [
    ("https://api.production.example.test", {"PHASE7_TARGET_ENV": "staging", "PHASE7_STAGING_CONFIRM": "ONLY-STAGING", "STAGING_ALLOWED_HOSTS": "api.production.example.test"}),
    ("https://api.staging.example.test", {"PHASE7_TARGET_ENV": "production", "PHASE7_STAGING_CONFIRM": "ONLY-STAGING", "STAGING_ALLOWED_HOSTS": "api.staging.example.test"}),
    ("https://other.staging.example.test", {"PHASE7_TARGET_ENV": "staging", "PHASE7_STAGING_CONFIRM": "ONLY-STAGING", "STAGING_ALLOWED_HOSTS": "api.staging.example.test"}),
    ("http://api.staging.example.test", {"PHASE7_TARGET_ENV": "staging", "PHASE7_STAGING_CONFIRM": "ONLY-STAGING", "STAGING_ALLOWED_HOSTS": "api.staging.example.test"}),
])
def test_staging_guard_rejects_production_or_unapproved_targets(raw, env):
    with pytest.raises(ValueError):
        staging_url(raw, "api", "https", env)

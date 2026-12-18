from pathlib import Path

import pytest
import yaml

from scripts.verify_backup_restore import local_source


def test_render_connection_budget_including_full_gateway_replacement():
    blueprint = yaml.safe_load((Path(__file__).resolve().parents[1] / "render.yaml").read_text())
    groups = {group["name"]: group["envVars"] for group in blueprint["envVarGroups"]}
    proposed_counts = {
        "sat-api": 3, "sat-ws-gateway": 8, "sat-lottery-worker": 2,
        "sat-cricket-worker": 2, "sat-outbox-relay": 2, "sat-aviator-engine": 2,
    }
    current = proposed = 0
    per_service = {}
    for service in blueprint["services"]:
        env = {}
        for entry in service["envVars"]:
            if "fromGroup" in entry:
                env.update({v["key"]: v.get("value") for v in groups[entry["fromGroup"]]})
            else:
                env[entry["key"]] = entry.get("value")
        count = service.get("numInstances", 1)
        capacity = int(env["DB_POOL_SIZE"]) + int(env["DB_MAX_OVERFLOW"])
        current += count * capacity
        size = proposed_counts.get(service["name"], count) * capacity
        proposed += size
        per_service[service["name"]] = size
        assert service.get("healthCheckPath", "/health") == "/health"

    assert current == 28
    assert proposed == 53
    assert max(per_service.values()) == 16
    # Full replacement of one service, one migration connection, and 12 operator/reserved slots.
    assert proposed + max(per_service.values()) + 1 + 12 <= 100


@pytest.mark.parametrize("url", [
    "postgresql://example@example.org/sat_test",
    "postgresql://example@localhost/sat",
    "postgresql://example@localhost/sat_test?host=remote.example",
    "sqlite:///sat_test",
])
def test_backup_restore_refuses_non_local_or_ambiguous_targets(url):
    with pytest.raises(ValueError):
        local_source(url)


def test_backup_restore_accepts_local_sat_test():
    assert local_source("postgresql+psycopg://test@localhost:5432/sat_test").database == "sat_test"

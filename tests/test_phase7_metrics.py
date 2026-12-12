from app.workers import metrics
from app.workers.runtime import bounded_backoff_seconds


def test_phase7_metrics_are_local_and_report_pool_and_aviator_quantiles(monkeypatch):
    monkeypatch.setattr(metrics, "_redis", False)

    class Pool:
        def size(self): return 4
        def checkedout(self): return 3
        def overflow(self): return 1

    class Engine:
        pool = Pool()

    pool_values = metrics.database_pool_values(Engine())
    assert pool_values["db_pool_checked_out"] == 3
    assert pool_values["db_pool_capacity"] >= 4

    before = len(metrics._aviator_action_samples["cancel"])
    metrics.observe_aviator_action_duration("cancel", 12.5)
    metrics.observe_websocket_fanout_lag(3.25)
    text = metrics.prometheus_text()
    assert f'action="cancel"' in text
    assert "sat_aviator_action_duration_ms_p95" in text
    assert f"sat_aviator_action_samples{{action=\"cancel\",instance=\"{metrics._instance}\"}} {before + 1}" in text
    assert "sat_websocket_fanout_lag_ms_p95" in text


def test_worker_database_retry_backoff_is_exponential_and_capped():
    assert [bounded_backoff_seconds(n) for n in range(1, 5)] == [1.0, 2.0, 4.0, 8.0]
    assert bounded_backoff_seconds(20) == 60.0


def test_aviator_boundary_metrics_keep_mode_and_percentiles_process_local():
    metrics.observe_aviator_action_stage("bet", "redis_lua", "legacy", 4.0)
    metrics.observe_aviator_action_stage("bet", "action_ack", "legacy", 18.0)
    text = metrics.prometheus_text()
    assert 'action="bet",boundary="redis_lua",mode="legacy"' in text
    assert 'action="bet",boundary="action_ack",mode="legacy"' in text
    assert "sat_aviator_action_stage_duration_ms_p50" in text
    assert "sat_aviator_action_stage_duration_ms_p95" in text
    assert "sat_aviator_action_stage_duration_ms_p99" in text

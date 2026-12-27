# Aviator main wallet observability

Import `aviator-wallet-alerts.yml` into the Prometheus-compatible alert manager. Scrape the application's existing `/metrics` endpoint and include API and repair-worker instances. Dashboard panels should use these series:

The API and WebSocket gateway metrics endpoints require the `X-Monitoring-Token` header. Configure scrapers with `MONITORING_TOKEN` from the approved secret store; do not place the token in a scrape file committed to source control.

- Repair backlog: `sat_aviator_wallet_repair_unrepaired_candidates_*` and `sat_aviator_wallet_repair_oldest_age_seconds_*`, grouped by case type.
- Repair health: `sat_aviator_wallet_repair_failures_total`, `sat_aviator_wallet_repair_attempts_total`, `sat_aviator_wallet_repair_attempt_cap_reached`, `sat_aviator_wallet_repair_worker_errors_total`, and `sat_aviator_wallet_stream_healthy`.
- Decision gaps: `sat_aviator_wallet_decided_cashout_without_credit`, `sat_aviator_wallet_debit_without_registration`, and `sat_aviator_wallet_refund_missing`.
- Reconciliation: `sat_aviator_wallet_vs_ledger_mismatch`.
- Latency: `sat_aviator_action_stage_duration_ms_p50`, `_p95`, `_p99`, and `_samples`, grouped by `boundary` (`redis_lua`, `action_ack`), `action` (`bet`, `cancel`, `cashout`), and `mode` (`legacy`, `main`). `action_ack` measures the API action computation up to acknowledgement; it excludes post-response client refresh. Do not call it full browser-to-ledger latency.

Each alert rule includes severity, owner, and a first diagnostic check in its annotations. Assign the named owner to a staffed on-call rotation before production activation. The stage latency series are process-local rolling percentiles; alert aggregation should filter to API instances and be treated as operational guidance, while the readiness benchmark records sample counts and raw test results.

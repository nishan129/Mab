# PostgreSQL model reference

Companion to [System architecture](system-architecture.md). This reference lists tables and columns declared by SQLAlchemy models in the audited working tree. The migration chain and runtime grants govern installed constraints, backfills, privileges, and historical changes. The running database was outside the scope of this inventory.

The repository declares **76 ORM tables** and **56 Alembic revisions**. The migration graph head is `57bc91df241a`. Alembic manages the separate `alembic_version` table. [Models](../app/models/__init__.py), [revisions](../alembic/versions), [runtime grants](../scripts/sql/grant_sat_runtime.sql).

**Required** reflects the primary key, explicit nullability, or SQLAlchemy mapped type annotation. Other constraints may impose additional conditions. FK targets are declared database references. Services also join some string and order identifiers directly. Application defaults run through SQLAlchemy. Server defaults belong to the database definition.

## Table index

| Module | Tables |
|---|---|
| [activity.py](../app/models/activity.py) | [daily_reward_claims](#daily_reward_claims), [daily_attendances](#daily_attendances), [gift_codes](#gift_codes), [user_gift_redemptions](#user_gift_redemptions) |
| [auth_state.py](../app/models/auth_state.py) | [revoked_tokens](#revoked_tokens), [sms_verification_challenges](#sms_verification_challenges), [sms_rate_buckets](#sms_rate_buckets), [refresh_tokens](#refresh_tokens), [admin_authenticators](#admin_authenticators), [step_up_tokens](#step_up_tokens) |
| [aviator.py](../app/models/aviator.py) | [aviator_rounds](#aviator_rounds), [aviator_game_state](#aviator_game_state), [aviator_bets](#aviator_bets), [aviator_actions](#aviator_actions), [aviator_auto_bet_settings](#aviator_auto_bet_settings) |
| [aviator_redis.py](../app/models/aviator_redis.py) | [aviator_wallets](#aviator_wallets), [aviator_round_history](#aviator_round_history), [aviator_bet_history](#aviator_bet_history), [aviator_wallet_ledger](#aviator_wallet_ledger), [aviator_engine_epoch](#aviator_engine_epoch), [aviator_wallet_repairs](#aviator_wallet_repairs), [aviator_projection_events](#aviator_projection_events) |
| [betting.py](../app/models/betting.py) | [bets](#bets) |
| [compliance.py](../app/models/compliance.py) | [responsible_gambling_limits](#responsible_gambling_limits), [self_exclusions](#self_exclusions), [audit_logs](#audit_logs), [idempotency_records](#idempotency_records) |
| [cricket.py](../app/models/cricket.py) | [cricket_matches](#cricket_matches), [cricket_fantasy_snapshots](#cricket_fantasy_snapshots), [cricket_provider_sync_state](#cricket_provider_sync_state), [cricket_demo_match_state](#cricket_demo_match_state), [cricket_bets](#cricket_bets) |
| [cricket_exchange.py](../app/models/cricket_exchange.py) | [cricket_markets](#cricket_markets), [cricket_selections](#cricket_selections), [cricket_exchange_bets](#cricket_exchange_bets), [cricket_market_events](#cricket_market_events) |
| [exchange.py](../app/models/exchange.py) | [exchange_orders](#exchange_orders), [exchange_matches](#exchange_matches), [exchange_market_state](#exchange_market_state), [exchange_audit_log](#exchange_audit_log) |
| [fantasy.py](../app/models/fantasy.py) | [fantasy_matches](#fantasy_matches), [fantasy_contests](#fantasy_contests), [fantasy_entries](#fantasy_entries) |
| [game.py](../app/models/game.py) | [games](#games) |
| [gamesession.py](../app/models/gamesession.py) | [game_sessions](#game_sessions) |
| [inventory.py](../app/models/inventory.py) | [user_bag_items](#user_bag_items), [mail_messages](#mail_messages), [user_favorites](#user_favorites) |
| [leadership.py](../app/models/leadership.py) | [leadership_epochs](#leadership_epochs) |
| [lottery.py](../app/models/lottery.py) | [lottery_periods](#lottery_periods), [lottery_bets](#lottery_bets) |
| [mini_roulette.py](../app/models/mini_roulette.py) | [mini_roulette_rounds](#mini_roulette_rounds), [mini_roulette_bets](#mini_roulette_bets), [mini_roulette_round_resolutions](#mini_roulette_round_resolutions) |
| [outbox.py](../app/models/outbox.py) | [outbox_events](#outbox_events) |
| [payment.py](../app/models/payment.py) | [payment_orders](#payment_orders), [payment_methods](#payment_methods), [deposit_utr_claims](#deposit_utr_claims), [payout_methods](#payout_methods), [withdrawal_orders](#withdrawal_orders), [withdrawal_ledger](#withdrawal_ledger) |
| [promotion.py](../app/models/promotion.py) | [affiliate_commissions](#affiliate_commissions) |
| [road_crossing.py](../app/models/road_crossing.py) | [road_rulesets](#road_rulesets), [road_rounds](#road_rounds), [road_actions](#road_actions), [road_resolutions](#road_resolutions) |
| [round.py](../app/models/round.py) | [rounds](#rounds) |
| [user.py](../app/models/user.py) | [users](#users), [user_credentials](#user_credentials) |
| [vip.py](../app/models/vip.py) | [vip_levels](#vip_levels), [user_vip_progress](#user_vip_progress) |
| [wallet.py](../app/models/wallet.py) | [wallets](#wallets), [wallet_ledger](#wallet_ledger), [wallet_holds](#wallet_holds), [wallet_reconciliation_progress](#wallet_reconciliation_progress), [wallet_transactions](#wallet_transactions) |

## Columns and model constraints

### daily_reward_claims

ORM class [DailyRewardClaim](../app/models/activity.py#L7).

| Column | SQLAlchemy type | Required | Keys and flags |
|---|---|---|---|
| `user_id` | `BigInteger` | Yes | PK, FK `users.id` (RESTRICT) |
| `reward` | `String(32)` | Yes | PK |
| `claim_day` | `Date` | Yes | PK |

### daily_attendances

ORM class [DailyAttendance](../app/models/activity.py#L15).

| Column | SQLAlchemy type | Required | Keys and flags |
|---|---|---|---|
| `id` | `Integer` | Yes | PK, auto-increment |
| `user_id` | `BigInteger` | Yes | unique, indexed, FK `users.id` (CASCADE) |
| `streak_days` | `Integer` | Yes | app default |
| `last_checkin_date` | `Date` | — | — |
| `total_claimed_bonus` | `Numeric(15, 2)` | — | app default |
| `updated_at` | `DateTime` | — | app default, app on-update |

### gift_codes

ORM class [GiftCode](../app/models/activity.py#L28).

| Column | SQLAlchemy type | Required | Keys and flags |
|---|---|---|---|
| `id` | `Integer` | Yes | PK, auto-increment |
| `code` | `String(50)` | Yes | unique, indexed |
| `reward_amount` | `Numeric(15, 2)` | Yes | — |
| `max_uses` | `Integer` | — | app default |
| `used_count` | `Integer` | — | app default |
| `is_active` | `Boolean` | — | app default |
| `expires_at` | `DateTime` | — | — |
| `created_at` | `DateTime` | — | app default |

### user_gift_redemptions

ORM class [UserGiftRedemption](../app/models/activity.py#L41).

| Column | SQLAlchemy type | Required | Keys and flags |
|---|---|---|---|
| `id` | `Integer` | Yes | PK, auto-increment |
| `user_id` | `BigInteger` | Yes | indexed, FK `users.id` (CASCADE) |
| `gift_code_id` | `Integer` | Yes | FK `gift_codes.id` (CASCADE) |
| `code` | `String(50)` | Yes | — |
| `amount_rewarded` | `Numeric(15, 2)` | Yes | — |
| `redeemed_at` | `DateTime` | — | app default |

Table-level definitions include Index `uk_user_gift_redemption`. See the model and migrations for predicates and expressions.

### revoked_tokens

ORM class [RevokedToken](../app/models/auth_state.py#L8).

| Column | SQLAlchemy type | Required | Keys and flags |
|---|---|---|---|
| `token_hash` | `String(64)` | Yes | PK |
| `expires_at` | `DateTime` | Yes | — |
| `revoked_at` | `DateTime` | Yes | app default |

Table-level definitions include Index `idx_revoked_tokens_expiry`. See the model and migrations for predicates and expressions.

### sms_verification_challenges

ORM class [SmsVerificationChallenge](../app/models/auth_state.py#L18).

| Column | SQLAlchemy type | Required | Keys and flags |
|---|---|---|---|
| `phone` | `String(20)` | Yes | PK |
| `scope` | `String(32)` | Yes | PK |
| `generation` | `String(32)` | Yes | — |
| `code_hash` | `String(64)` | Yes | — |
| `expires_at` | `DateTime` | Yes | indexed |

### sms_rate_buckets

ORM class [SmsRateBucket](../app/models/auth_state.py#L28).

| Column | SQLAlchemy type | Required | Keys and flags |
|---|---|---|---|
| `key` | `String(64)` | Yes | PK |
| `count` | `Integer` | Yes | — |
| `expires_at` | `DateTime` | Yes | — |

### refresh_tokens

ORM class [RefreshToken](../app/models/auth_state.py#L36).

| Column | SQLAlchemy type | Required | Keys and flags |
|---|---|---|---|
| `token_hash` | `String(64)` | Yes | PK |
| `user_id` | `BigInteger` | Yes | indexed, FK `users.id` (CASCADE) |
| `family_id` | `String(36)` | Yes | indexed |
| `expires_at` | `DateTime` | Yes | indexed |
| `session_started_at` | `DateTime` | Yes | app default |
| `used_at` | `DateTime` | — | — |
| `revoked_at` | `DateTime` | — | — |
| `replaced_by` | `String(64)` | — | — |
| `ip` | `String(45)` | — | — |
| `user_agent` | `String(512)` | — | — |
| `created_at` | `DateTime` | Yes | app default |

### admin_authenticators

ORM class [AdminAuthenticator](../app/models/auth_state.py#L53).

| Column | SQLAlchemy type | Required | Keys and flags |
|---|---|---|---|
| `user_id` | `BigInteger` | Yes | PK, FK `users.id` (CASCADE) |
| `key_id` | `String(64)` | Yes | — |
| `encrypted_seed` | `LargeBinary` | Yes | — |
| `last_used_step` | `BigInteger` | Yes | app default |
| `failure_count` | `Integer` | Yes | app default |
| `failure_window_until` | `DateTime` | — | — |

### step_up_tokens

ORM class [StepUpToken](../app/models/auth_state.py#L64).

| Column | SQLAlchemy type | Required | Keys and flags |
|---|---|---|---|
| `token_hash` | `String(64)` | Yes | PK |
| `user_id` | `BigInteger` | Yes | indexed, FK `users.id` (CASCADE) |
| `action` | `String(40)` | Yes | — |
| `expires_at` | `DateTime` | Yes | indexed |
| `used_at` | `DateTime` | — | — |
| `created_at` | `DateTime` | Yes | app default |

### aviator_rounds

ORM class [AviatorRound](../app/models/aviator.py#L12).

| Column | SQLAlchemy type | Required | Keys and flags |
|---|---|---|---|
| `id` | `Integer` | Yes | PK, auto-increment |
| `server_seed_hash` | `String(64)` | — | — |
| `server_seed` | `String(64)` | — | — |
| `client_seed` | `String(128)` | — | — |
| `nonce` | `BigInteger` | — | — |
| `crash_multiplier` | `Numeric(18, 2)` | Yes | — |
| `state` | `String(12)` | Yes | app default |
| `started_at` | `DateTime` | — | — |
| `crashed_at` | `DateTime` | — | — |
| `created_at` | `DateTime` | Yes | app default |

Table-level definitions include CheckConstraint `ck_aviator_round_state`. See the model and migrations for predicates and expressions.

### aviator_game_state

ORM class [AviatorGameState](../app/models/aviator.py#L29).

| Column | SQLAlchemy type | Required | Keys and flags |
|---|---|---|---|
| `id` | `SmallInteger` | Yes | PK, app default |
| `round_id` | `Integer` | Yes | — |
| `phase` | `String(12)` | Yes | — |
| `crash` | `Numeric(18, 2)` | Yes | — |
| `phase_started_at` | `DateTime` | Yes | — |
| `phase_ends_at` | `DateTime` | Yes | — |
| `flight_started_at` | `DateTime` | — | — |
| `bot_bets` | `JSONB` | Yes | app default |
| `updated_at` | `DateTime` | Yes | app default, app on-update |

Table-level definitions include CheckConstraint `ck_aviator_game_state_singleton`, CheckConstraint `ck_aviator_game_state_phase`. See the model and migrations for predicates and expressions.

### aviator_bets

ORM class [AviatorBet](../app/models/aviator.py#L47).

| Column | SQLAlchemy type | Required | Keys and flags |
|---|---|---|---|
| `id` | `BigInteger` | Yes | PK, auto-increment |
| `user_id` | `BigInteger` | Yes | indexed, FK `users.id` (RESTRICT) |
| `round_id` | `Integer` | Yes | indexed |
| `panel` | `Integer` | Yes | — |
| `amount` | `Numeric(18, 2)` | Yes | — |
| `auto_cashout` | `Numeric(10, 2)` | — | — |
| `cashout_multiplier` | `Numeric(10, 2)` | — | — |
| `payout` | `Numeric(18, 2)` | Yes | app default |
| `auto_bet` | `Boolean` | Yes | app default |
| `status` | `String(12)` | Yes | app default |
| `wallet_mode` | `String(8)` | Yes | app default, server default |
| `redis_registration_state` | `String(12)` | Yes | app default, server default |
| `created_at` | `DateTime` | Yes | app default |

Table-level definitions include Index `ix_aviator_bets_user_round`, Index `ix_aviator_bets_status`, Index `ix_aviator_bets_round_status`, Index `ix_aviator_bets_user_created`, Index `uq_aviator_bet_round_user_panel`, CheckConstraint `ck_aviator_bet_panel`, CheckConstraint `ck_aviator_bet_amount`, CheckConstraint `ck_aviator_bet_auto_cashout`, CheckConstraint `ck_aviator_bet_status`, CheckConstraint `ck_aviator_bet_wallet_mode`, CheckConstraint `ck_aviator_bet_redis_registration_state`. See the model and migrations for predicates and expressions.

### aviator_actions

ORM class [AviatorAction](../app/models/aviator.py#L82).

| Column | SQLAlchemy type | Required | Keys and flags |
|---|---|---|---|
| `id` | `BigInteger` | Yes | PK, auto-increment |
| `user_id` | `BigInteger` | Yes | FK `users.id` (RESTRICT) |
| `idempotency_key` | `String(80)` | Yes | — |
| `request_hash` | `String(64)` | Yes | — |
| `action` | `String(12)` | Yes | — |
| `round_id` | `Integer` | Yes | — |
| `panel` | `SmallInteger` | Yes | — |
| `result` | `JSON().with_variant(JSONB, 'postgresql')` | Yes | — |
| `created_at` | `DateTime` | Yes | app default |

Table-level definitions include UniqueConstraint `uq_aviator_action_user_key`, Index `ix_aviator_actions_created_at`. See the model and migrations for predicates and expressions.

### aviator_auto_bet_settings

ORM class [AviatorAutoBetSetting](../app/models/aviator.py#L100).

| Column | SQLAlchemy type | Required | Keys and flags |
|---|---|---|---|
| `id` | `Integer` | Yes | PK, auto-increment |
| `user_id` | `BigInteger` | Yes | indexed, FK `users.id` (RESTRICT) |
| `panel` | `Integer` | Yes | — |
| `enabled` | `Boolean` | Yes | app default |
| `amount` | `Numeric(18, 2)` | Yes | — |
| `auto_cashout` | `Numeric(10, 2)` | — | — |
| `stop_on_win` | `Numeric(18, 2)` | — | — |
| `stop_on_loss` | `Numeric(18, 2)` | — | — |
| `rounds_remaining` | `Integer` | — | — |
| `realized_net` | `Numeric(18, 2)` | Yes | app default |
| `created_at` | `DateTime` | Yes | app default |
| `updated_at` | `DateTime` | Yes | app default, app on-update |

Table-level definitions include UniqueConstraint `uq_aviator_auto_bet_user_panel`, CheckConstraint `ck_aviator_auto_bet_panel`, CheckConstraint `ck_aviator_auto_bet_amount`, CheckConstraint `ck_aviator_auto_bet_rounds`. See the model and migrations for predicates and expressions.

### aviator_wallets

ORM class [AviatorRedisWallet](../app/models/aviator_redis.py#L9).

| Column | SQLAlchemy type | Required | Keys and flags |
|---|---|---|---|
| `user_id` | `BigInteger` | Yes | PK, FK `users.id` (CASCADE) |
| `balance_minor` | `BigInteger` | Yes | — |
| `created_at` | `DateTime` | Yes | — |
| `updated_at` | `DateTime` | Yes | — |

Table-level definitions include CheckConstraint `ck_aviator_wallet_balance_nonnegative`. See the model and migrations for predicates and expressions.

### aviator_round_history

ORM class [AviatorRedisRound](../app/models/aviator_redis.py#L18).

| Column | SQLAlchemy type | Required | Keys and flags |
|---|---|---|---|
| `round_id` | `Integer` | Yes | PK |
| `server_seed` | `String(64)` | — | — |
| `server_seed_hash` | `String(64)` | Yes | — |
| `client_seed` | `String(128)` | Yes | — |
| `nonce` | `BigInteger` | Yes | — |
| `crash_point` | `Numeric(8, 2)` | — | — |
| `state` | `String(12)` | Yes | — |
| `betting_ends_at_ms` | `BigInteger` | Yes | — |
| `started_at_ms` | `BigInteger` | — | — |
| `crashed_at_ms` | `BigInteger` | — | — |

Table-level definitions include CheckConstraint `ck_aviator_round_history_state`. See the model and migrations for predicates and expressions.

### aviator_bet_history

ORM class [AviatorRedisBet](../app/models/aviator_redis.py#L33).

| Column | SQLAlchemy type | Required | Keys and flags |
|---|---|---|---|
| `bet_id` | `BigInteger` | Yes | PK |
| `user_id` | `BigInteger` | Yes | FK `users.id` (CASCADE) |
| `round_id` | `Integer` | Yes | FK `aviator_round_history.round_id` (CASCADE) |
| `panel` | `SmallInteger` | Yes | — |
| `amount_minor` | `BigInteger` | Yes | — |
| `auto_cashout_minor` | `BigInteger` | — | — |
| `cashed_out` | `Boolean` | Yes | app default |
| `cashout_multiplier` | `Numeric(10, 4)` | — | — |
| `payout_minor` | `BigInteger` | Yes | app default |
| `status` | `String(12)` | Yes | — |
| `created_at_ms` | `BigInteger` | Yes | — |

Table-level definitions include UniqueConstraint `uq_aviator_bet_history_user_round_panel`, CheckConstraint `ck_aviator_bet_history_panel`, CheckConstraint `ck_aviator_bet_history_amount`, CheckConstraint `ck_aviator_bet_history_status`, Index `ix_aviator_bet_history_user_round`, Index `ix_aviator_bet_history_round_status`. See the model and migrations for predicates and expressions.

### aviator_wallet_ledger

ORM class [AviatorRedisWalletLedger](../app/models/aviator_redis.py#L56).

| Column | SQLAlchemy type | Required | Keys and flags |
|---|---|---|---|
| `id` | `BigInteger` | Yes | PK, auto-increment |
| `user_id` | `BigInteger` | Yes | FK `aviator_wallets.user_id` (CASCADE) |
| `round_id` | `Integer` | Yes | — |
| `bet_id` | `String(80)` | Yes | — |
| `panel` | `SmallInteger` | Yes | — |
| `action` | `String(16)` | Yes | — |
| `amount_minor` | `BigInteger` | Yes | — |
| `balance_before_minor` | `BigInteger` | Yes | — |
| `balance_after_minor` | `BigInteger` | Yes | — |
| `idempotency_key` | `String(100)` | Yes | — |
| `created_at` | `DateTime` | Yes | — |

Table-level definitions include UniqueConstraint `uq_aviator_wallet_ledger_idem`, Index `ix_aviator_wallet_ledger_user_time`, Index `ix_aviator_wallet_ledger_round_action`. See the model and migrations for predicates and expressions.

### aviator_engine_epoch

ORM class [AviatorEngineEpoch](../app/models/aviator_redis.py#L76).

| Column | SQLAlchemy type | Required | Keys and flags |
|---|---|---|---|
| `id` | `SmallInteger` | Yes | PK, app default |
| `epoch` | `BigInteger` | Yes | app default |
| `wallet_stream_anchor` | `String(160)` | — | — |
| `updated_at` | `DateTime` | Yes | — |

### aviator_wallet_repairs

ORM class [AviatorWalletRepair](../app/models/aviator_redis.py#L85).

| Column | SQLAlchemy type | Required | Keys and flags |
|---|---|---|---|
| `id` | `BigInteger` | Yes | PK, auto-increment |
| `case_type` | `String(24)` | Yes | — |
| `bet_id` | `BigInteger` | Yes | — |
| `event_id` | `String(128)` | — | — |
| `attempt_count` | `Integer` | Yes | app default |
| `first_seen_at` | `DateTime` | Yes | — |
| `last_attempt_at` | `DateTime` | — | — |
| `next_attempt_at` | `DateTime` | Yes | — |
| `last_error` | `String(500)` | — | — |
| `completed_at` | `DateTime` | — | — |

Table-level definitions include UniqueConstraint `uq_aviator_wallet_repair_case_bet`, CheckConstraint `ck_aviator_wallet_repair_case`, CheckConstraint `ck_aviator_wallet_repair_attempts`, Index `ix_aviator_wallet_repair_due`. See the model and migrations for predicates and expressions.

### aviator_projection_events

ORM class [AviatorProjectionEvent](../app/models/aviator_redis.py#L107).

| Column | SQLAlchemy type | Required | Keys and flags |
|---|---|---|---|
| `event_id` | `String(128)` | Yes | PK |
| `stream_id` | `String(64)` | Yes | unique |
| `event_type` | `String(32)` | Yes | — |
| `epoch` | `BigInteger` | Yes | — |
| `status` | `String(20)` | Yes | — |
| `projected_at` | `DateTime` | Yes | — |

Table-level definitions include CheckConstraint `ck_aviator_projection_events_status`, Index `ix_aviator_projection_events_epoch_status`. See the model and migrations for predicates and expressions.

### bets

ORM class [Bet](../app/models/betting.py#L8).

| Column | SQLAlchemy type | Required | Keys and flags |
|---|---|---|---|
| `id` | `Integer` | Yes | PK, auto-increment |
| `user_id` | `BigInteger` | Yes | indexed, FK `users.id` (CASCADE) |
| `provider_id` | `String(50)` | Yes | — |
| `game_id` | `String(100)` | Yes | indexed |
| `game_name` | `String(150)` | Yes | — |
| `game_type` | `String(50)` | — | indexed |
| `round_number` | `String(100)` | — | indexed |
| `selected_option` | `String(150)` | — | — |
| `result` | `String(255)` | — | — |
| `bet_amount` | `Numeric(15, 2)` | Yes | — |
| `win_amount` | `Numeric(15, 2)` | Yes | app default |
| `refund_amount` | `Numeric(15, 2)` | Yes | app default |
| `actual_profit_loss` | `Numeric(15, 2)` | — | — |
| `multiplier` | `Numeric(10, 2)` | Yes | app default |
| `status` | `String(20)` | Yes | app default |
| `idempotency_key` | `String(128)` | — | — |
| `placed_at` | `DateTime` | — | indexed, app default |
| `settled_at` | `DateTime` | — | — |

Table-level definitions include Index `idx_bets_user_placed_at`, Index `idx_bets_user_status_placed`, UniqueConstraint `uq_bets_user_idempotency`. See the model and migrations for predicates and expressions.

### responsible_gambling_limits

ORM class [ResponsibleGamblingLimit](../app/models/compliance.py#L7).

| Column | SQLAlchemy type | Required | Keys and flags |
|---|---|---|---|
| `user_id` | `BigInteger` | Yes | PK, FK `users.id` (CASCADE) |
| `daily_deposit_limit` | `Numeric(15, 2)` | — | — |
| `weekly_deposit_limit` | `Numeric(15, 2)` | — | — |
| `monthly_deposit_limit` | `Numeric(15, 2)` | — | — |
| `daily_loss_limit` | `Numeric(15, 2)` | — | — |
| `session_time_limit_minutes` | `Integer` | — | — |
| `updated_at` | `DateTime` | — | app default, app on-update |

### self_exclusions

ORM class [SelfExclusion](../app/models/compliance.py#L21).

| Column | SQLAlchemy type | Required | Keys and flags |
|---|---|---|---|
| `id` | `Integer` | Yes | PK, auto-increment |
| `user_id` | `BigInteger` | Yes | indexed, FK `users.id` (CASCADE) |
| `start_at` | `DateTime` | Yes | app default |
| `end_at` | `DateTime` | — | — |
| `is_permanent` | `Boolean` | — | app default |
| `reason` | `String(255)` | — | — |
| `created_at` | `DateTime` | — | app default |

### audit_logs

ORM class [AuditLog](../app/models/compliance.py#L33).

| Column | SQLAlchemy type | Required | Keys and flags |
|---|---|---|---|
| `id` | `Integer` | Yes | PK, auto-increment |
| `admin_id` | `BigInteger` | — | indexed |
| `action` | `String(100)` | Yes | — |
| `target_type` | `String(50)` | Yes | — |
| `target_id` | `String(100)` | Yes | — |
| `details` | `String(1000)` | — | — |
| `ip_address` | `String(45)` | — | — |
| `created_at` | `DateTime` | — | indexed, app default |

### idempotency_records

ORM class [IdempotencyRecord](../app/models/compliance.py#L46).

| Column | SQLAlchemy type | Required | Keys and flags |
|---|---|---|---|
| `key` | `String(128)` | Yes | PK |
| `user_id` | `BigInteger` | — | FK `users.id` (CASCADE) |
| `command_type` | `String(64)` | — | — |
| `idempotency_key` | `String(128)` | — | — |
| `request_path` | `String(255)` | Yes | — |
| `request_hash` | `String(64)` | Yes | — |
| `response_status` | `Integer` | Yes | — |
| `response_body` | `Text` | Yes | — |
| `status` | `String(20)` | — | — |
| `expires_at` | `DateTime` | — | — |
| `created_at` | `DateTime` | Yes | app default |

Table-level definitions include Index `uq_idempotency_scope_key`, Index `ix_idempotency_expires_at`. See the model and migrations for predicates and expressions.

### cricket_matches

ORM class [CricketMatch](../app/models/cricket.py#L7).

| Column | SQLAlchemy type | Required | Keys and flags |
|---|---|---|---|
| `id` | `String(64)` | Yes | PK |
| `external_id` | `String(64)` | — | indexed |
| `category` | `String(20)` | Yes | indexed |
| `tournament` | `String(150)` | Yes | — |
| `match_type` | `String(20)` | — | app default |
| `stadium` | `String(150)` | Yes | — |
| `stadium_image` | `String(255)` | — | app default |
| `start_time` | `String(100)` | Yes | — |
| `scheduled_at` | `DateTime` | — | — |
| `status_text` | `String(100)` | Yes | — |
| `live_summary` | `String(255)` | — | — |
| `home_code` | `String(20)` | Yes | — |
| `home_name` | `String(100)` | Yes | — |
| `home_logo` | `String(255)` | Yes | — |
| `home_flag` | `String(10)` | — | app default |
| `home_score` | `String(100)` | — | app default |
| `away_code` | `String(20)` | Yes | — |
| `away_name` | `String(100)` | Yes | — |
| `away_logo` | `String(255)` | Yes | — |
| `away_flag` | `String(10)` | — | app default |
| `away_score` | `String(100)` | — | app default |
| `toss_home_odds` | `Float` | — | — |
| `toss_away_odds` | `Float` | — | — |
| `toss_status` | `String(20)` | Yes | app default |
| `toss_winner` | `String(20)` | — | — |
| `match_home_odds` | `Float` | — | — |
| `match_away_odds` | `Float` | — | — |
| `match_status` | `String(20)` | Yes | app default |
| `match_winner` | `String(20)` | — | — |
| `is_live` | `Boolean` | — | app default |
| `is_completed` | `Boolean` | — | app default |
| `feed_misses` | `Integer` | Yes | server default |
| `fantasy_enabled` | `Boolean` | Yes | app default |
| `created_at` | `DateTime` | — | app default |
| `updated_at` | `DateTime` | — | app default, app on-update |

### cricket_fantasy_snapshots

ORM class [CricketFantasySnapshot](../app/models/cricket.py#L60).

| Column | SQLAlchemy type | Required | Keys and flags |
|---|---|---|---|
| `match_id` | `String(64)` | Yes | PK, FK `cricket_matches.id` (CASCADE) |
| `squad_data` | `Text` | — | — |
| `scorecard_data` | `Text` | — | — |
| `points_data` | `Text` | — | — |
| `last_errors` | `Text` | — | — |
| `squad_synced_at` | `DateTime` | — | — |
| `scorecard_synced_at` | `DateTime` | — | — |
| `points_synced_at` | `DateTime` | — | — |
| `updated_at` | `DateTime` | Yes | app default, app on-update |

### cricket_provider_sync_state

ORM class [CricketProviderSyncState](../app/models/cricket.py#L76).

| Column | SQLAlchemy type | Required | Keys and flags |
|---|---|---|---|
| `id` | `Integer` | Yes | PK |
| `last_sync_at` | `DateTime` | — | — |
| `last_discovery_at` | `DateTime` | — | — |
| `next_sync_at` | `DateTime` | — | — |
| `hits_today` | `Integer` | — | — |
| `hits_limit` | `Integer` | — | — |

### cricket_demo_match_state

ORM class [CricketDemoMatchState](../app/models/cricket.py#L88).

| Column | SQLAlchemy type | Required | Keys and flags |
|---|---|---|---|
| `id` | `String(64)` | Yes | PK |
| `payload` | `Text` | Yes | — |
| `updated_at` | `DateTime` | Yes | app default |

### cricket_bets

ORM class [CricketBet](../app/models/cricket.py#L97).

| Column | SQLAlchemy type | Required | Keys and flags |
|---|---|---|---|
| `id` | `Integer` | Yes | PK, auto-increment |
| `bet_uuid` | `String(64)` | Yes | unique, indexed |
| `master_bet_id` | `Integer` | — | unique, FK `bets.id` (SET NULL) |
| `user_id` | `BigInteger` | Yes | indexed, FK `users.id` (CASCADE) |
| `match_id` | `String(64)` | Yes | indexed, FK `cricket_matches.id` (CASCADE) |
| `market_type` | `String(20)` | Yes | indexed |
| `selected_team` | `String(20)` | Yes | — |
| `odds` | `Float` | Yes | — |
| `bet_type` | `String(8)` | Yes | app default, server default |
| `bet_amount` | `Numeric(15, 2)` | Yes | — |
| `liability` | `Numeric(15, 2)` | Yes | app default, server default |
| `potential_profit` | `Numeric(15, 2)` | Yes | app default, server default |
| `actual_profit_loss` | `Numeric(15, 2)` | — | — |
| `cash_stake` | `Numeric(15, 2)` | Yes | app default |
| `bonus_stake` | `Numeric(15, 2)` | Yes | app default |
| `win_amount` | `Numeric(15, 2)` | Yes | app default |
| `refund_amount` | `Numeric(15, 2)` | Yes | app default |
| `multiplier` | `Float` | Yes | app default |
| `status` | `String(20)` | Yes | indexed, app default |
| `winning_team` | `String(20)` | — | — |
| `idempotency_key` | `String(128)` | — | — |
| `ip_address` | `String(45)` | — | — |
| `placed_at` | `DateTime` | — | indexed, app default |
| `settled_at` | `DateTime` | — | — |

Table-level definitions include UniqueConstraint `uq_cricket_bet_user_idempotency`, Index `idx_cricket_bets_user_status`, Index `idx_cricket_bets_match_market`. See the model and migrations for predicates and expressions.

### cricket_markets

ORM class [Market](../app/models/cricket_exchange.py#L21).

| Column | SQLAlchemy type | Required | Keys and flags |
|---|---|---|---|
| `id` | `BigInteger` | Yes | PK |
| `match_id` | `String(64)` | Yes | — |
| `market_type` | `Text` | Yes | — |
| `status` | `Text` | Yes | — |
| `result_selection_id` | `BigInteger` | — | — |
| `opens_at` | `DateTime(timezone=True)` | Yes | — |
| `closes_at` | `DateTime(timezone=True)` | Yes | — |
| `settled_at` | `DateTime(timezone=True)` | — | — |
| `settled_by` | `Integer` | — | FK `users.id` |
| `version` | `Integer` | Yes | server default |
| `created_at` | `DateTime(timezone=True)` | Yes | server default |

Table-level definitions include UniqueConstraint, CheckConstraint, CheckConstraint, ForeignKeyConstraint `fk_cricket_winner`. See the model and migrations for predicates and expressions.

### cricket_selections

ORM class [Selection](../app/models/cricket_exchange.py#L47).

| Column | SQLAlchemy type | Required | Keys and flags |
|---|---|---|---|
| `id` | `BigInteger` | Yes | PK |
| `market_id` | `BigInteger` | Yes | FK `cricket_markets.id` |
| `code` | `Text` | Yes | — |
| `name` | `Text` | Yes | — |
| `odds_back` | `Numeric(8, 2)` | Yes | — |
| `odds_lay` | `Numeric(8, 2)` | Yes | — |
| `updated_at` | `DateTime(timezone=True)` | Yes | — |

Table-level definitions include UniqueConstraint, UniqueConstraint, CheckConstraint. See the model and migrations for predicates and expressions.

### cricket_exchange_bets

ORM class [Wager](../app/models/cricket_exchange.py#L63).

| Column | SQLAlchemy type | Required | Keys and flags |
|---|---|---|---|
| `id` | `Uuid` | Yes | PK |
| `user_id` | `Integer` | Yes | FK `users.id` |
| `market_id` | `BigInteger` | Yes | FK `cricket_markets.id` |
| `selection_id` | `BigInteger` | Yes | — |
| `side` | `Text` | Yes | — |
| `stake` | `Numeric(18, 2)` | Yes | — |
| `odds` | `Numeric(8, 2)` | Yes | — |
| `liability` | `Numeric(18, 2)` | Yes | — |
| `potential_payout` | `Numeric(18, 2)` | Yes | — |
| `status` | `Text` | Yes | — |
| `payout` | `Numeric(18, 2)` | — | — |
| `idempotency_key` | `String(64)` | Yes | — |
| `request_hash` | `String(64)` | Yes | — |
| `created_at` | `DateTime(timezone=True)` | Yes | — |
| `settled_at` | `DateTime(timezone=True)` | — | — |

Table-level definitions include UniqueConstraint, ForeignKeyConstraint, CheckConstraint, CheckConstraint, CheckConstraint, CheckConstraint, CheckConstraint, Index `ix_cxb_market`, Index `ix_cxb_history`, Index `ix_cxb_selection`. See the model and migrations for predicates and expressions.

### cricket_market_events

ORM class [MarketEvent](../app/models/cricket_exchange.py#L96).

| Column | SQLAlchemy type | Required | Keys and flags |
|---|---|---|---|
| `id` | `BigInteger` | Yes | PK |
| `market_id` | `BigInteger` | Yes | FK `cricket_markets.id` |
| `event_type` | `Text` | Yes | — |
| `actor` | `Text` | Yes | — |
| `payload` | `JSONB` | Yes | — |
| `created_at` | `DateTime(timezone=True)` | Yes | — |

### exchange_orders

ORM class [ExchangeOrder](../app/models/exchange.py#L7).

| Column | SQLAlchemy type | Required | Keys and flags |
|---|---|---|---|
| `id` | `BigInteger().with_variant(Integer, 'sqlite')` | Yes | PK, auto-increment |
| `order_uuid` | `String(64)` | Yes | unique, indexed |
| `user_id` | `BigInteger` | Yes | indexed, FK `users.id` (RESTRICT) |
| `match_id` | `String(64)` | Yes | FK `cricket_matches.id` (RESTRICT) |
| `market_type` | `String(20)` | Yes | — |
| `selection` | `String(20)` | Yes | — |
| `side` | `String(4)` | Yes | — |
| `price` | `Numeric(8, 3)` | Yes | — |
| `stake` | `Numeric(14, 2)` | Yes | — |
| `matched_stake` | `Numeric(14, 2)` | Yes | app default |
| `unmatched_stake` | `Numeric(14, 2)` | Yes | — |
| `liability_reserved` | `Numeric(14, 2)` | Yes | — |
| `status` | `String(20)` | Yes | app default |
| `time_in_force` | `String(3)` | Yes | app default |
| `idempotency_key` | `String(128)` | Yes | — |
| `created_at` | `DateTime` | Yes | app default |
| `updated_at` | `DateTime` | Yes | app default, app on-update |

Table-level definitions include UniqueConstraint `uq_exchange_orders_user_idempotency`, CheckConstraint `ck_exchange_orders_stake_positive`, CheckConstraint `ck_exchange_orders_price_range`, CheckConstraint `ck_exchange_orders_matched_range`, CheckConstraint `ck_exchange_orders_unmatched_consistent`, CheckConstraint `ck_exchange_orders_side`, CheckConstraint `ck_exchange_orders_status`, CheckConstraint `ck_exchange_orders_tif`, Index `ix_exchange_orders_book_priority`. See the model and migrations for predicates and expressions.

### exchange_matches

ORM class [ExchangeMatch](../app/models/exchange.py#L37).

| Column | SQLAlchemy type | Required | Keys and flags |
|---|---|---|---|
| `id` | `BigInteger().with_variant(Integer, 'sqlite')` | Yes | PK, auto-increment |
| `match_uuid` | `String(64)` | Yes | unique, indexed |
| `match_id` | `String(64)` | Yes | FK `cricket_matches.id` (RESTRICT) |
| `market_type` | `String(20)` | Yes | — |
| `selection` | `String(20)` | Yes | — |
| `back_order_id` | `BigInteger` | — | FK `exchange_orders.id` (RESTRICT) |
| `lay_order_id` | `BigInteger` | — | FK `exchange_orders.id` (RESTRICT) |
| `back_user_id` | `BigInteger` | — | FK `users.id` (RESTRICT) |
| `lay_user_id` | `BigInteger` | — | FK `users.id` (RESTRICT) |
| `counterparty_type` | `String(8)` | Yes | — |
| `price` | `Numeric(8, 3)` | Yes | — |
| `matched_stake` | `Numeric(14, 2)` | Yes | — |
| `settled_at` | `DateTime` | — | — |
| `created_at` | `DateTime` | Yes | app default |

Table-level definitions include CheckConstraint `ck_exchange_matches_stake_positive`, CheckConstraint `ck_exchange_matches_counterparty`, CheckConstraint `ck_exchange_matches_sides`, Index `ix_exchange_matches_market`. See the model and migrations for predicates and expressions.

### exchange_market_state

ORM class [ExchangeMarketState](../app/models/exchange.py#L59).

| Column | SQLAlchemy type | Required | Keys and flags |
|---|---|---|---|
| `id` | `Integer` | Yes | PK, auto-increment |
| `match_id` | `String(64)` | Yes | FK `cricket_matches.id` (CASCADE) |
| `market_type` | `String(20)` | Yes | — |
| `status` | `String(10)` | Yes | app default |
| `suspended_reason` | `String(255)` | — | — |
| `book_version` | `BigInteger` | Yes | app default |
| `updated_at` | `DateTime` | Yes | app default, app on-update |

Table-level definitions include UniqueConstraint `uq_exchange_market_state_match_market`, CheckConstraint `ck_exchange_market_state_status`. See the model and migrations for predicates and expressions.

### exchange_audit_log

ORM class [ExchangeAuditLog](../app/models/exchange.py#L72).

| Column | SQLAlchemy type | Required | Keys and flags |
|---|---|---|---|
| `id` | `BigInteger().with_variant(Integer, 'sqlite')` | Yes | PK, auto-increment |
| `actor_type` | `String(10)` | Yes | — |
| `actor_id` | `String(64)` | — | — |
| `action` | `String(50)` | Yes | — |
| `entity_type` | `String(40)` | Yes | — |
| `entity_id` | `String(100)` | Yes | — |
| `before_json` | `Text` | — | — |
| `after_json` | `Text` | — | — |
| `ip_address` | `String(45)` | — | — |
| `created_at` | `DateTime` | Yes | app default |

### fantasy_matches

ORM class [FantasyMatch](../app/models/fantasy.py#L7).

| Column | SQLAlchemy type | Required | Keys and flags |
|---|---|---|---|
| `match_id` | `String(64)` | Yes | PK |
| `display_name` | `String(255)` | Yes | — |
| `competition_name` | `String(150)` | Yes | — |
| `home_team_name` | `String(100)` | Yes | — |
| `home_team_code` | `String(20)` | Yes | — |
| `home_team_logo` | `String(255)` | — | — |
| `away_team_name` | `String(100)` | Yes | — |
| `away_team_code` | `String(20)` | Yes | — |
| `away_team_logo` | `String(255)` | — | — |
| `start_at` | `DateTime` | Yes | — |
| `registration_closes_at` | `DateTime` | Yes | — |
| `is_lineup_announced` | `Boolean` | — | app default |
| `status` | `String(20)` | Yes | app default |
| `created_at` | `DateTime` | — | app default |

### fantasy_contests

ORM class [FantasyContest](../app/models/fantasy.py#L28).

| Column | SQLAlchemy type | Required | Keys and flags |
|---|---|---|---|
| `contest_id` | `String(64)` | Yes | PK |
| `match_id` | `String(64)` | Yes | indexed, FK `fantasy_matches.match_id` (CASCADE) |
| `entry_fee` | `Numeric(10, 2)` | Yes | app default |
| `current_prize_pool` | `Numeric(15, 2)` | Yes | — |
| `max_prize_pool` | `Numeric(15, 2)` | Yes | — |
| `first_prize` | `Numeric(15, 2)` | Yes | — |
| `current_capacity` | `Integer` | Yes | — |
| `filled_spots` | `Integer` | Yes | app default |
| `max_spots` | `Integer` | Yes | — |
| `capacity_milestones` | `String(100)` | — | app default |
| `created_at` | `DateTime` | — | app default |

### fantasy_entries

ORM class [FantasyEntry](../app/models/fantasy.py#L47).

| Column | SQLAlchemy type | Required | Keys and flags |
|---|---|---|---|
| `id` | `Integer` | Yes | PK, auto-increment |
| `contest_id` | `String(64)` | Yes | indexed, FK `fantasy_contests.contest_id` (CASCADE) |
| `user_id` | `BigInteger` | Yes | indexed, FK `users.id` (CASCADE) |
| `lineup_payload` | `Text` | — | — |
| `total_fantasy_points` | `Numeric(8, 2)` | — | app default |
| `final_rank` | `Integer` | — | — |
| `winnings_amount` | `Numeric(15, 2)` | — | app default |
| `created_at` | `DateTime` | — | app default |

### games

ORM class [Game](../app/models/game.py#L7).

| Column | SQLAlchemy type | Required | Keys and flags |
|---|---|---|---|
| `id` | `String(100)` | Yes | PK |
| `name` | `String(150)` | Yes | — |
| `provider` | `String(50)` | Yes | indexed |
| `category` | `String(50)` | Yes | indexed |
| `icon_url` | `String(255)` | — | — |
| `is_hot` | `Boolean` | — | app default |
| `is_new` | `Boolean` | — | app default |
| `min_bet` | `Numeric(10, 2)` | — | app default |
| `max_bet` | `Numeric(10, 2)` | — | app default |
| `rtp` | `Numeric(5, 2)` | — | app default |
| `status` | `String(20)` | — | app default |
| `created_at` | `DateTime` | — | app default |

### game_sessions

ORM class [GameSession](../app/models/gamesession.py#L12).

| Column | SQLAlchemy type | Required | Keys and flags |
|---|---|---|---|
| `id` | `String(36)` | Yes | PK |
| `user_id` | `Integer` | Yes | indexed, FK `users.id` (CASCADE) |
| `game_id` | `String(100)` | Yes | indexed, FK `games.id` (CASCADE) |
| `status` | `String(10)` | Yes | app default |
| `created_at` | `DateTime` | Yes | app default |
| `expires_at` | `DateTime` | Yes | — |
| `ended_at` | `DateTime` | — | — |

Table-level definitions include Index `uq_game_sessions_active`. See the model and migrations for predicates and expressions.

### user_bag_items

ORM class [UserBagItem](../app/models/inventory.py#L7).

| Column | SQLAlchemy type | Required | Keys and flags |
|---|---|---|---|
| `id` | `Integer` | Yes | PK, auto-increment |
| `user_id` | `BigInteger` | Yes | indexed, FK `users.id` (CASCADE) |
| `item_unique_id` | `String(64)` | Yes | unique |
| `item_id` | `Integer` | Yes | — |
| `item_name` | `String(100)` | Yes | — |
| `value` | `Numeric(10, 2)` | Yes | app default |
| `is_claimed` | `Boolean` | — | app default |
| `expire_time` | `DateTime` | — | — |
| `created_at` | `DateTime` | — | app default |

### mail_messages

ORM class [MailMessage](../app/models/inventory.py#L23).

| Column | SQLAlchemy type | Required | Keys and flags |
|---|---|---|---|
| `id` | `Integer` | Yes | PK, auto-increment |
| `user_id` | `BigInteger` | — | indexed, FK `users.id` (CASCADE) |
| `title` | `String(200)` | Yes | — |
| `content` | `String(1000)` | Yes | — |
| `reward_amount` | `Numeric(10, 2)` | — | app default |
| `is_reward_claimed` | `Boolean` | — | app default |
| `is_read` | `Boolean` | — | app default |
| `created_at` | `DateTime` | — | app default |

### user_favorites

ORM class [UserFavorite](../app/models/inventory.py#L36).

| Column | SQLAlchemy type | Required | Keys and flags |
|---|---|---|---|
| `id` | `Integer` | Yes | PK, auto-increment |
| `user_id` | `BigInteger` | Yes | indexed, FK `users.id` (CASCADE) |
| `game_id` | `String(100)` | Yes | — |
| `created_at` | `DateTime` | — | app default |

Table-level definitions include Index `uk_user_game_fav`. See the model and migrations for predicates and expressions.

### leadership_epochs

ORM class [LeadershipEpoch](../app/models/leadership.py#L8).

| Column | SQLAlchemy type | Required | Keys and flags |
|---|---|---|---|
| `role` | `String(32)` | Yes | PK |
| `epoch` | `BigInteger` | Yes | app default, server default |
| `holder_id` | `String(100)` | — | — |
| `updated_at` | `DateTime` | Yes | app default |

Table-level definitions include CheckConstraint `ck_leadership_epochs_role`, CheckConstraint `ck_leadership_epochs_epoch_nonnegative`. See the model and migrations for predicates and expressions.

### lottery_periods

ORM class [LotteryPeriod](../app/models/lottery.py#L7).

| Column | SQLAlchemy type | Required | Keys and flags |
|---|---|---|---|
| `id` | `Integer` | Yes | PK, auto-increment |
| `game_type` | `String(50)` | Yes | indexed |
| `issue_number` | `String(50)` | Yes | indexed |
| `result_number` | `Integer` | — | — |
| `result_color` | `String(50)` | — | — |
| `result_size` | `String(20)` | — | — |
| `block_hash` | `String(100)` | — | — |
| `extra_data` | `String(255)` | — | — |
| `seed_commitment` | `String(64)` | — | — |
| `server_seed` | `String(64)` | — | — |
| `status` | `String(20)` | — | indexed, app default |
| `start_time` | `DateTime` | Yes | — |
| `end_time` | `DateTime` | Yes | indexed |
| `created_at` | `DateTime` | — | app default |

Table-level definitions include UniqueConstraint `uq_lottery_game_issue`, Index `idx_lottery_game_status`, Index `idx_lottery_game_end_time`. See the model and migrations for predicates and expressions.

### lottery_bets

ORM class [LotteryBet](../app/models/lottery.py#L37).

| Column | SQLAlchemy type | Required | Keys and flags |
|---|---|---|---|
| `id` | `Integer` | Yes | PK, auto-increment |
| `user_id` | `BigInteger` | Yes | indexed, FK `users.id` (CASCADE) |
| `period_id` | `Integer` | Yes | indexed, FK `lottery_periods.id` (CASCADE) |
| `game_type` | `String(50)` | Yes | indexed |
| `issue_number` | `String(50)` | Yes | indexed |
| `bet_type` | `String(30)` | Yes | — |
| `bet_select` | `String(50)` | Yes | — |
| `bet_amount` | `Numeric(15, 2)` | Yes | — |
| `multiple` | `Integer` | Yes | app default |
| `fee_amount` | `Numeric(15, 2)` | — | app default |
| `net_amount` | `Numeric(15, 2)` | Yes | — |
| `win_amount` | `Numeric(15, 2)` | — | app default |
| `status` | `String(20)` | — | indexed, app default |
| `placed_at` | `DateTime` | — | indexed, app default |
| `settled_at` | `DateTime` | — | — |
| `idempotency_key` | `String(128)` | — | — |
| `request_hash` | `String(64)` | — | — |

Table-level definitions include UniqueConstraint `uq_lottery_bet_user_idempotency`, Index `idx_lottery_bets_user_placed`. See the model and migrations for predicates and expressions.

### mini_roulette_rounds

ORM class [MiniRouletteRound](../app/models/mini_roulette.py#L12).

| Column | SQLAlchemy type | Required | Keys and flags |
|---|---|---|---|
| `id` | `String(36)` | Yes | PK, app default |
| `user_id` | `Integer` | Yes | FK `users.id` (RESTRICT) |
| `wallet_hold_id` | `BigInteger` | — | unique, FK `wallet_holds.id` (RESTRICT) |
| `commitment_idempotency_key` | `String(128)` | Yes | — |
| `idempotency_key` | `String(128)` | — | — |
| `request_hash` | `String(64)` | Yes | — |
| `layout_hash` | `String(64)` | — | — |
| `status` | `String(20)` | Yes | app default |
| `currency` | `String(3)` | Yes | app default |
| `config_version` | `Integer` | Yes | — |
| `config_hash` | `String(64)` | Yes | — |
| `total_stake_minor` | `BigInteger` | Yes | app default |
| `gross_payout_minor` | `BigInteger` | Yes | app default |
| `net_result_minor` | `BigInteger` | Yes | app default |
| `commitment_id` | `String(36)` | Yes | unique |
| `commitment_hash` | `String(64)` | Yes | — |
| `commitment_receipt` | `JSON` | Yes | — |
| `nonce` | `BigInteger` | Yes | — |
| `encrypted_server_seed` | `LargeBinary` | — | — |
| `server_seed_iv` | `LargeBinary` | — | — |
| `client_seed` | `String(128)` | — | — |
| `winning_number` | `Integer` | — | — |
| `rng_receipt` | `JSON` | — | — |
| `accepted_at` | `DateTime` | — | — |
| `commitment_expires_at` | `DateTime` | — | — |
| `drawn_at` | `DateTime` | — | — |
| `settled_at` | `DateTime` | — | — |
| `created_at` | `DateTime` | Yes | app default |

Table-level definitions include UniqueConstraint `uq_mr_round_user_idempotency`, UniqueConstraint `uq_mr_commitment_user_idempotency`, UniqueConstraint `uq_mr_round_rng_nonce`, CheckConstraint `ck_mr_round_currency_inr`, CheckConstraint `ck_mr_round_total_stake`, CheckConstraint `ck_mr_round_payout`, CheckConstraint `ck_mr_round_winning_number`, CheckConstraint `ck_mr_round_status`, Index `ix_mr_rounds_user_created`, Index `ix_mr_rounds_pending`, Index `ix_mr_rounds_accepted`, Index `uq_mr_one_unresolved_round_per_user`. See the model and migrations for predicates and expressions.

### mini_roulette_bets

ORM class [MiniRouletteBet](../app/models/mini_roulette.py#L63).

| Column | SQLAlchemy type | Required | Keys and flags |
|---|---|---|---|
| `id` | `BigInteger().with_variant(Integer, 'sqlite')` | Yes | PK, auto-increment |
| `round_id` | `String(36)` | Yes | FK `mini_roulette_rounds.id` (RESTRICT) |
| `position_id` | `String(48)` | Yes | — |
| `bet_type` | `String(16)` | Yes | — |
| `covered_numbers` | `JSON` | Yes | — |
| `stake_minor` | `BigInteger` | Yes | — |
| `multiplier_milli` | `Integer` | Yes | — |
| `is_winner` | FK-inferred / see source | — | — |
| `payout_minor` | `BigInteger` | Yes | app default |

Table-level definitions include UniqueConstraint `uq_mr_bet_round_position`, CheckConstraint `ck_mr_bet_stake_whole_rupee`, CheckConstraint `ck_mr_bet_payout`, CheckConstraint `ck_mr_bet_multiplier`, Index `ix_mr_bets_round`. See the model and migrations for predicates and expressions.

### mini_roulette_round_resolutions

ORM class [MiniRouletteRoundResolution](../app/models/mini_roulette.py#L86).

| Column | SQLAlchemy type | Required | Keys and flags |
|---|---|---|---|
| `id` | `BigInteger().with_variant(Integer, 'sqlite')` | Yes | PK, auto-increment |
| `round_id` | `String(36)` | Yes | unique, FK `mini_roulette_rounds.id` (RESTRICT) |
| `operator_user_id` | `Integer` | Yes | FK `users.id` (RESTRICT) |
| `action` | `String(20)` | Yes | — |
| `reason` | `String(500)` | Yes | — |
| `idempotency_key` | `String(128)` | Yes | unique |
| `created_at` | `DateTime` | Yes | app default |

Table-level definitions include CheckConstraint `ck_mr_resolution_refund_only`, Index `ix_mr_resolution_operator_created`. See the model and migrations for predicates and expressions.

### outbox_events

ORM class [OutboxEvent](../app/models/outbox.py#L8).

| Column | SQLAlchemy type | Required | Keys and flags |
|---|---|---|---|
| `event_id` | `String(36)` | Yes | PK |
| `aggregate_type` | `String(100)` | Yes | — |
| `aggregate_id` | `String(100)` | Yes | — |
| `event_type` | `String(100)` | Yes | — |
| `payload` | `JSON` | Yes | — |
| `created_at` | `DateTime` | Yes | app default |
| `available_at` | `DateTime` | Yes | app default |
| `status` | `String(16)` | Yes | app default, server default |
| `attempts` | `Integer` | Yes | app default, server default |
| `last_error` | `String(500)` | — | — |
| `dedup_key` | `String(255)` | Yes | — |

Table-level definitions include CheckConstraint `ck_outbox_events_status`, CheckConstraint `ck_outbox_events_attempts_nonnegative`, UniqueConstraint `uq_outbox_events_dedup_key`, Index `ix_outbox_events_status_available_created`, Index `ix_outbox_events_status_created`. See the model and migrations for predicates and expressions.

### payment_orders

ORM class [PaymentOrder](../app/models/payment.py#L7).

| Column | SQLAlchemy type | Required | Keys and flags |
|---|---|---|---|
| `order_id` | `String(64)` | Yes | PK |
| `user_id` | `BigInteger` | Yes | indexed, FK `users.id` (CASCADE) |
| `amount` | `Numeric(15, 2)` | Yes | — |
| `currency` | `String(10)` | Yes | app default |
| `pay_channel` | `String(50)` | Yes | — |
| `payment_method_id` | `Integer` | — | indexed, FK `payment_methods.id` (SET NULL) |
| `payment_method_name` | `String(100)` | — | — |
| `status` | `String(20)` | Yes | app default |
| `utr_number` | `String(30)` | — | indexed |
| `utr_submitted_at` | `DateTime` | — | — |
| `review_remark` | `String(500)` | — | — |
| `qr_code` | `String(255)` | — | — |
| `idempotency_key` | `String(128)` | — | unique |
| `gateway_reference` | `String(128)` | — | — |
| `pay_url` | `String(500)` | — | — |
| `expire_time` | `DateTime` | Yes | — |
| `confirmed_at` | `DateTime` | — | — |
| `created_at` | `DateTime` | — | app default |

### payment_methods

ORM class [PaymentMethod](../app/models/payment.py#L32).

| Column | SQLAlchemy type | Required | Keys and flags |
|---|---|---|---|
| `id` | `Integer` | Yes | PK, auto-increment |
| `code` | `String(50)` | Yes | unique, indexed |
| `name` | `String(100)` | Yes | — |
| `type` | `String(20)` | Yes | — |
| `logo_url` | `String(500)` | — | — |
| `qr_code_url` | `String(500)` | — | — |
| `instructions` | `Text` | — | — |
| `upi_id` | `String(128)` | — | — |
| `account_holder` | `String(100)` | — | — |
| `bank_name` | `String(100)` | — | — |
| `account_number` | `String(255)` | — | — |
| `ifsc_code` | `String(11)` | — | — |
| `gateway_code` | `String(50)` | — | — |
| `min_amount` | `Numeric(15, 2)` | Yes | — |
| `max_amount` | `Numeric(15, 2)` | Yes | — |
| `is_active` | `Boolean` | Yes | app default |
| `created_at` | `DateTime` | Yes | app default |
| `updated_at` | `DateTime` | Yes | app default, app on-update |

### deposit_utr_claims

ORM class [DepositUtrClaim](../app/models/payment.py#L56).

| Column | SQLAlchemy type | Required | Keys and flags |
|---|---|---|---|
| `utr_normalized` | `String(30)` | Yes | PK |
| `claimed_at` | `DateTime` | Yes | app default |

### payout_methods

ORM class [PayoutMethod](../app/models/payment.py#L64).

| Column | SQLAlchemy type | Required | Keys and flags |
|---|---|---|---|
| `id` | `Integer` | Yes | PK, auto-increment |
| `user_id` | `BigInteger` | Yes | indexed, FK `users.id` (CASCADE) |
| `type` | `String(20)` | Yes | — |
| `account_holder` | `String(100)` | Yes | — |
| `account_number` | `String(255)` | — | — |
| `bank_name` | `String(100)` | — | — |
| `ifsc_code` | `String(20)` | — | — |
| `upi_id` | `String(100)` | — | — |
| `phone` | `String(20)` | — | — |
| `is_deleted` | `Boolean` | — | app default |
| `created_at` | `DateTime` | — | app default |

### withdrawal_orders

ORM class [WithdrawalOrder](../app/models/payment.py#L83).

| Column | SQLAlchemy type | Required | Keys and flags |
|---|---|---|---|
| `order_id` | `String(64)` | Yes | PK |
| `user_id` | `BigInteger` | Yes | indexed, FK `users.id` (CASCADE) |
| `payout_method_id` | `BigInteger` | Yes | FK `payout_methods.id` |
| `amount` | `Numeric(15, 2)` | Yes | — |
| `available_balance` | `Numeric(15, 2)` | — | — |
| `cash_reserved_amount` | `Numeric(15, 2)` | — | — |
| `bonus_reserved_amount` | `Numeric(15, 2)` | — | — |
| `fee_amount` | `Numeric(15, 2)` | Yes | app default |
| `status` | `String(20)` | Yes | indexed, app default |
| `idempotency_key` | `String(128)` | — | unique |
| `reviewed_at` | `DateTime` | — | — |
| `paid_at` | `DateTime` | — | — |
| `speedup_requested` | `Boolean` | — | app default |
| `reviewed_by` | `BigInteger` | — | — |
| `rejection_reason` | `String(255)` | — | — |
| `settled_at` | `DateTime` | — | — |
| `created_at` | `DateTime` | — | app default |

### withdrawal_ledger

ORM class [WithdrawalLedger](../app/models/payment.py#L108).

| Column | SQLAlchemy type | Required | Keys and flags |
|---|---|---|---|
| `id` | `Integer` | Yes | PK, auto-increment |
| `user_id` | `BigInteger` | Yes | indexed, FK `users.id` (RESTRICT) |
| `withdrawal_id` | `String(64)` | Yes | indexed, FK `withdrawal_orders.order_id` (RESTRICT) |
| `transaction_type` | `String(20)` | Yes | — |
| `amount` | `Numeric(15, 2)` | Yes | — |
| `balance_after` | `Numeric(15, 2)` | Yes | — |
| `description` | `Text` | Yes | — |
| `created_at` | `DateTime` | Yes | app default |

### affiliate_commissions

ORM class [AffiliateCommission](../app/models/promotion.py#L7).

| Column | SQLAlchemy type | Required | Keys and flags |
|---|---|---|---|
| `id` | `Integer` | Yes | PK, auto-increment |
| `user_id` | `BigInteger` | Yes | indexed, FK `users.id` (CASCADE) |
| `from_user_id` | `BigInteger` | Yes | indexed, FK `users.id` (CASCADE) |
| `tier` | `Integer` | Yes | app default |
| `turnover_amount` | `Numeric(15, 2)` | Yes | — |
| `commission_rate` | `Numeric(5, 4)` | Yes | app default |
| `commission_amount` | `Numeric(15, 2)` | Yes | — |
| `status` | `String(20)` | — | indexed, app default |
| `created_at` | `DateTime` | — | indexed, app default |
| `claimed_at` | `DateTime` | — | — |

### road_rulesets

ORM class [RoadRuleset](../app/models/road_crossing.py#L10).

| Column | SQLAlchemy type | Required | Keys and flags |
|---|---|---|---|
| `id` | `String(64)` | Yes | PK |
| `difficulty` | `String(20)` | Yes | — |
| `version` | `Integer` | Yes | — |
| `terms` | `JSON` | Yes | — |
| `rules_hash` | `String(64)` | Yes | unique |
| `status` | `String(20)` | Yes | app default |
| `submitted_by` | `BigInteger` | — | FK `users.id` (RESTRICT) |
| `submitted_at` | `DateTime` | — | — |
| `approved_by` | `BigInteger` | — | FK `users.id` (RESTRICT) |
| `approved_at` | `DateTime` | — | — |
| `created_at` | `DateTime` | Yes | app default |

Table-level definitions include UniqueConstraint `uq_road_ruleset_difficulty_version`, CheckConstraint `ck_road_ruleset_status`, Index `ix_road_ruleset_active`. See the model and migrations for predicates and expressions.

### road_rounds

ORM class [RoadRound](../app/models/road_crossing.py#L32).

| Column | SQLAlchemy type | Required | Keys and flags |
|---|---|---|---|
| `id` | `String(36)` | Yes | PK |
| `user_id` | `BigInteger` | Yes | FK `users.id` (RESTRICT) |
| `ruleset_id` | `String(64)` | Yes | FK `road_rulesets.id` (RESTRICT) |
| `status` | `String(20)` | Yes | app default |
| `version` | `Integer` | Yes | app default |
| `currency` | `String(3)` | Yes | app default |
| `stake_minor` | `BigInteger` | — | — |
| `last_safe_lane` | `Integer` | Yes | app default |
| `attempted_lane` | `Integer` | — | — |
| `gross_offered_minor` | `BigInteger` | — | — |
| `gross_paid_minor` | `BigInteger` | — | — |
| `refund_minor` | `BigInteger` | Yes | app default |
| `net_result_minor` | `BigInteger` | — | — |
| `result_reason` | `String(32)` | — | — |
| `bet_id` | `Integer` | — | unique, FK `bets.id` (RESTRICT) |
| `wallet_hold_id` | `BigInteger` | — | unique, FK `wallet_holds.id` (RESTRICT) |
| `nonce` | `String(36)` | Yes | unique |
| `commitment_hash` | `String(64)` | Yes | — |
| `commitment_receipt` | `JSON` | Yes | — |
| `encrypted_server_seed` | `LargeBinary` | — | — |
| `server_seed_iv` | `LargeBinary` | — | — |
| `client_seed` | `String(128)` | — | — |
| `receipt` | `JSON` | — | — |
| `accepted_at` | `DateTime` | — | — |
| `expires_at` | `DateTime` | — | — |
| `hard_expires_at` | `DateTime` | — | — |
| `settled_at` | `DateTime` | — | — |
| `created_at` | `DateTime` | Yes | app default |

Table-level definitions include CheckConstraint `ck_road_round_currency_inr`, CheckConstraint `ck_road_round_progress_nonnegative`, CheckConstraint `ck_road_round_stake_positive`, CheckConstraint `ck_road_round_gross_nonnegative`, CheckConstraint `ck_road_round_refund_nonnegative`, CheckConstraint `ck_road_round_status`, Index `ix_road_round_user_created`, Index `ix_road_round_due`, Index `uq_road_one_unresolved_round_per_user`. See the model and migrations for predicates and expressions.

### road_actions

ORM class [RoadAction](../app/models/road_crossing.py#L81).

| Column | SQLAlchemy type | Required | Keys and flags |
|---|---|---|---|
| `id` | `BigInteger().with_variant(Integer, 'sqlite')` | Yes | PK, auto-increment |
| `round_id` | `String(36)` | Yes | FK `road_rounds.id` (RESTRICT) |
| `version` | `Integer` | Yes | — |
| `action` | `String(24)` | Yes | — |
| `outcome` | `String(16)` | — | — |
| `lane` | `Integer` | — | — |
| `multiplier_bps` | `Integer` | — | — |
| `gross_offered_minor` | `BigInteger` | — | — |
| `draw_digest` | `String(64)` | — | — |
| `created_at` | `DateTime` | Yes | app default |

Table-level definitions include UniqueConstraint `uq_road_action_round_version`, CheckConstraint `ck_road_action_type`, Index `ix_road_action_round`. See the model and migrations for predicates and expressions.

### road_resolutions

ORM class [RoadResolution](../app/models/road_crossing.py#L103).

| Column | SQLAlchemy type | Required | Keys and flags |
|---|---|---|---|
| `id` | `String(36)` | Yes | PK |
| `round_id` | `String(36)` | Yes | FK `road_rounds.id` (RESTRICT) |
| `requested_by` | `BigInteger` | Yes | FK `users.id` (RESTRICT) |
| `approved_by` | `BigInteger` | — | FK `users.id` (RESTRICT) |
| `action` | `String(16)` | Yes | app default |
| `status` | `String(16)` | Yes | app default |
| `reason` | `String(500)` | Yes | — |
| `request_key` | `String(128)` | Yes | unique |
| `created_at` | `DateTime` | Yes | app default |
| `approved_at` | `DateTime` | — | — |

Table-level definitions include UniqueConstraint `uq_road_resolution_round_status`, CheckConstraint `ck_road_resolution_action`, CheckConstraint `ck_road_resolution_status`, Index `ix_road_resolution_queue`. See the model and migrations for predicates and expressions.

### rounds

ORM class [Round](../app/models/round.py#L15).

| Column | SQLAlchemy type | Required | Keys and flags |
|---|---|---|---|
| `id` | `Integer` | Yes | PK |
| `game_id` | FK-inferred / see source | Yes | FK `games.id` |
| `period` | `String(24)` | Yes | — |
| `status` | `String(10)` | Yes | app default |
| `start_at` | `DateTime` | Yes | — |
| `bet_close_at` | `DateTime` | Yes | — |
| `end_at` | `DateTime` | Yes | — |
| `server_seed` | `String(64)` | Yes | — |
| `seed_commitment` | `String(64)` | Yes | — |
| `result` | `JSON` | — | — |
| `result_hash` | `String(64)` | — | — |
| `total_staked` | `Integer` | Yes | app default |
| `total_paid` | `Integer` | Yes | app default |
| `settled_at` | `DateTime` | — | — |
| `void_reason` | `String(200)` | — | — |

Table-level definitions include UniqueConstraint `game_round_game_period`, Index `ix_rounds_status_end`. See the model and migrations for predicates and expressions.

### users

ORM class [User](../app/models/user.py#L8).

| Column | SQLAlchemy type | Required | Keys and flags |
|---|---|---|---|
| `id` | `Integer` | Yes | PK, auto-increment |
| `user_id` | `Uuid(as_uuid=True)` | Yes | app default |
| `signup_user_id` | `String(30)` | — | — |
| `mobile` | `String(20)` | — | unique, indexed |
| `email` | `String(255)` | — | — |
| `nickname` | `String(50)` | — | — |
| `avatar_id` | `String(50)` | — | app default |
| `channel` | `String(100)` | — | indexed |
| `login_channel` | `String(100)` | — | — |
| `agent_id` | `BigInteger` | — | indexed, FK `users.id` |
| `parent_agent_id` | `BigInteger` | — | FK `users.id` |
| `signup_ip` | `String(45)` | — | — |
| `last_login_ip` | `String(45)` | — | — |
| `last_login_at` | `DateTime` | — | — |
| `is_guest` | `Boolean` | — | app default |
| `status` | `String(20)` | — | app default |
| `role` | `String(20)` | — | app default |
| `first_recharge_at` | `DateTime` | — | — |
| `age_verified` | `Boolean` | — | app default |
| `state` | `String(100)` | — | — |
| `withdraw_pin` | `String(100)` | — | — |
| `created_at` | `DateTime` | — | app default |

Table-level definitions include UniqueConstraint `uq_users_user_id`, UniqueConstraint `uq_users_signup_user_id`. See the model and migrations for predicates and expressions.

### user_credentials

ORM class [UserCredential](../app/models/user.py#L53).

| Column | SQLAlchemy type | Required | Keys and flags |
|---|---|---|---|
| `id` | `Integer` | Yes | PK, auto-increment |
| `user_id` | `BigInteger` | Yes | indexed, FK `users.id` (CASCADE) |
| `identity_type` | `String(30)` | Yes | — |
| `identifier` | `String(255)` | Yes | — |
| `credential_hash` | `String(255)` | — | — |
| `created_at` | `DateTime` | — | app default |
| `updated_at` | `DateTime` | — | app default, app on-update |

Table-level definitions include Index `uk_identity_type_identifier`. See the model and migrations for predicates and expressions.

### vip_levels

ORM class [VipLevel](../app/models/vip.py#L7).

| Column | SQLAlchemy type | Required | Keys and flags |
|---|---|---|---|
| `level` | `Integer` | Yes | PK |
| `required_experience` | `BigInteger` | Yes | — |
| `level_up_bonus` | `Numeric(10, 2)` | Yes | — |
| `daily_cashback_percent` | `Numeric(5, 2)` | Yes | — |
| `monthly_cashback_percent` | `Numeric(5, 2)` | Yes | — |
| `weekly_salary` | `Numeric(10, 2)` | — | app default |

### user_vip_progress

ORM class [UserVipProgress](../app/models/vip.py#L20).

| Column | SQLAlchemy type | Required | Keys and flags |
|---|---|---|---|
| `user_id` | `BigInteger` | Yes | PK, FK `users.id` (CASCADE) |
| `current_level` | `Integer` | Yes | FK `vip_levels.level`, app default |
| `current_experience` | `BigInteger` | Yes | app default |
| `daily_cashback_claimed` | `Numeric(10, 2)` | — | app default |
| `monthly_cashback_claimed` | `Numeric(10, 2)` | — | app default |
| `updated_at` | `DateTime` | — | app default, app on-update |

### wallets

ORM class [Wallet](../app/models/wallet.py#L8).

| Column | SQLAlchemy type | Required | Keys and flags |
|---|---|---|---|
| `id` | `Integer` | Yes | PK, auto-increment |
| `user_id` | `BigInteger` | Yes | unique, indexed, FK `users.id` (RESTRICT) |
| `cash_balance` | `Numeric(18, 2)` | Yes | app default |
| `deposit_balance` | `Numeric(18, 2)` | Yes | app default |
| `withdrawable_balance` | `Numeric(18, 2)` | Yes | app default |
| `bonus_balance` | `Numeric(18, 2)` | Yes | app default |
| `wager_requirement` | `Numeric(18, 2)` | Yes | app default |
| `gullak_balance` | `Numeric(18, 2)` | Yes | app default |
| `frozen_withdrawal` | `Numeric(18, 2)` | Yes | app default |
| `frozen_game` | `Numeric(18, 2)` | Yes | app default |
| `total_deposited` | `Numeric(18, 2)` | Yes | app default |
| `deposit_count` | `Integer` | Yes | app default |
| `total_withdrawn` | `Numeric(18, 2)` | Yes | app default |
| `withdrawal_count` | `Integer` | Yes | app default |
| `lifetime_bet` | `Numeric(18, 2)` | Yes | app default |
| `lifetime_win` | `Numeric(18, 2)` | Yes | app default |
| `best_multiplier` | `Numeric(18, 2)` | — | app default |
| `best_win` | `Numeric(18, 2)` | — | app default |
| `updated_at` | `DateTime` | — | app default, app on-update |

### wallet_ledger

ORM class [WalletLedger](../app/models/wallet.py#L87).

| Column | SQLAlchemy type | Required | Keys and flags |
|---|---|---|---|
| `id` | `BigInteger().with_variant(Integer, 'sqlite')` | Yes | PK, auto-increment |
| `user_id` | `BigInteger` | Yes | indexed, FK `users.id` (RESTRICT) |
| `wallet_id` | `Integer` | Yes | indexed, FK `wallets.id` (RESTRICT) |
| `transaction_id` | `String(100)` | Yes | indexed |
| `field` | `String(40)` | Yes | — |
| `entry_type` | `String(40)` | Yes | — |
| `amount` | `Numeric(18, 2)` | Yes | — |
| `balance_before` | `Numeric(18, 2)` | Yes | — |
| `balance_after` | `Numeric(18, 2)` | Yes | — |
| `reference_type` | `String(50)` | — | — |
| `reference_id` | `String(100)` | — | — |
| `idempotency_key` | `String(160)` | — | — |
| `request_hash` | `String(64)` | — | — |
| `txn_uuid` | `String(64)` | — | unique, indexed |
| `txn_type` | `String(40)` | — | indexed |
| `created_at` | `DateTime` | Yes | indexed, app default |

Table-level definitions include UniqueConstraint `uq_wallet_ledger_idempotency_field`, UniqueConstraint `uq_wallet_ledger_transaction_field`, Index `uq_cricket_ledger_movement`, Index `uq_wallet_ledger_reference_entry_kind`, CheckConstraint `ck_wallet_ledger_entry_type`. See the model and migrations for predicates and expressions.

### wallet_holds

ORM class [WalletHold](../app/models/wallet.py#L122).

| Column | SQLAlchemy type | Required | Keys and flags |
|---|---|---|---|
| `id` | `BigInteger().with_variant(Integer, 'sqlite')` | Yes | PK, auto-increment |
| `wallet_id` | `Integer` | Yes | indexed, FK `wallets.id` (RESTRICT) |
| `user_id` | `BigInteger` | Yes | indexed, FK `users.id` (RESTRICT) |
| `amount` | `Numeric(18, 2)` | Yes | — |
| `field` | `String(40)` | Yes | — |
| `status` | `String(12)` | Yes | app default |
| `idempotency_key` | `String(160)` | Yes | — |
| `request_hash` | `String(64)` | Yes | — |
| `reference_type` | `String(50)` | — | — |
| `reference_id` | `String(100)` | — | — |
| `created_at` | `DateTime` | Yes | app default |
| `updated_at` | `DateTime` | Yes | app default, app on-update |

Table-level definitions include UniqueConstraint `uq_wallet_holds_idempotency`, CheckConstraint `ck_wallet_holds_positive_amount`, CheckConstraint `ck_wallet_holds_status`. See the model and migrations for predicates and expressions.

### wallet_reconciliation_progress

ORM class [WalletReconciliationProgress](../app/models/wallet.py#L143).

| Column | SQLAlchemy type | Required | Keys and flags |
|---|---|---|---|
| `id` | `Integer` | Yes | PK |
| `cursor_wallet_id` | `Integer` | Yes | server default |
| `pass_max_id` | `Integer` | — | — |
| `pass_total` | `BigInteger` | Yes | server default |
| `pass_checked` | `BigInteger` | Yes | server default |
| `last_full_pass_at` | `DateTime(timezone=True)` | — | — |

Table-level definitions include CheckConstraint `ck_wallet_reconciliation_singleton`. See the model and migrations for predicates and expressions.

### wallet_transactions

ORM class [WalletTransaction](../app/models/wallet.py#L156).

| Column | SQLAlchemy type | Required | Keys and flags |
|---|---|---|---|
| `id` | `Integer` | Yes | PK, auto-increment |
| `request_key` | `String(64)` | — | unique, indexed |
| `user_id` | `BigInteger` | Yes | indexed, FK `users.id` (RESTRICT) |
| `admin_id` | `BigInteger` | Yes | indexed, FK `users.id` (RESTRICT) |
| `amount` | `Numeric(15, 2)` | Yes | — |
| `balance_after` | `Numeric(15, 2)` | Yes | — |
| `transaction_type` | `String(40)` | Yes | — |
| `reason` | `Text` | Yes | — |
| `created_at` | `DateTime` | Yes | indexed, app default |

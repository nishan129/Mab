# API route reference

Companion to [System architecture](system-architecture.md). The route inventory expands FastAPI decorators and router mounts in the audited working tree. Handler links lead to request fields, defaults, response shapes, rate limits, and command-specific checks.

The main app declares **201** method/path combinations, including its conditional socket aliases. The dedicated gateway declares **5**. Automatically generated FastAPI documentation and CORS middleware handling are outside these counts.

Session means the handler uses the current-user dependency. Operator rows name the permission. Password/TOTP identifies handlers that request additional admin verification. Public means the route declares no session dependency. Feature gates, IP budgets, and downstream checks can still apply. Most JSON handlers use the shared application envelope. SSE, WebSockets, health, metrics, QR files, and middleware errors have their own formats.

## Main FastAPI app

### Application entry point

| Method | Path | Access | Handler | Notes |
|---|---|---|---|---|
| GET | `/` | Public | [root](../app/main.py#L259) | — |
| GET | `/health` | Public | [health_check](../app/main.py#L243) | — |
| GET | `/ready` | Public | [readiness_check](../app/main.py#L254) | — |
| GET | `/readyz` | Public | [readiness_check](../app/main.py#L254) | — |

### Auth

| Method | Path | Access | Handler | Notes |
|---|---|---|---|---|
| POST | `/api/account/logout` | Session | [logout](../app/api/v1/auth.py#L101) | — |
| POST | `/api/account/phone/login` | Phone/password or guest | [phone_login](../app/api/v1/auth.py#L65) | — |
| POST | `/api/account/register` | Firebase phone ID token | [register](../app/api/v1/auth.py#L79) | — |
| POST | `/api/auth/refresh` | Refresh cookie | [refresh_session](../app/api/v1/auth.py#L119) | — |
| POST | `/api/auth/step-up` | Session | [step_up](../app/api/v1/auth.py#L153) | — |

### Account

| Method | Path | Access | Handler | Notes |
|---|---|---|---|---|
| POST | `/api/account/add/favorite` | Session | [add_favorite](../app/api/v1/account.py#L159) | — |
| POST | `/api/account/bag` | Session | [get_bag_items](../app/api/v1/account.py#L126) | — |
| POST | `/api/account/del/favorite` | Session | [del_favorite](../app/api/v1/account.py#L174) | — |
| POST | `/api/account/favorite/list` | Session | [list_favorites](../app/api/v1/account.py#L186) | — |
| POST | `/api/account/get/gullak` | Session | [claim_gullak_piggy_bank](../app/api/v1/account.py#L147) | — |
| POST | `/api/account/info` | Session | [get_account_info](../app/api/v1/account.py#L29) | — |
| POST | `/api/account/md/email` | Session | [update_email](../app/api/v1/account.py#L81) | — |
| POST | `/api/account/md/name` | Session | [update_nickname](../app/api/v1/account.py#L67) | — |
| POST | `/api/account/md/passwd` | Session | [update_password](../app/api/v1/account.py#L92) | — |
| POST | `/api/account/security/set-withdraw-pin` | Session | [set_withdraw_pin](../app/api/v1/account.py#L196) | — |
| POST | `/api/account/update/head` | Session | [update_avatar](../app/api/v1/account.py#L115) | — |

### Cashier

| Method | Path | Access | Handler | Notes |
|---|---|---|---|---|
| POST | `/api/account/add/withdrawal/payType` | Session | [add_withdrawal_pay_type](../app/api/v1/cashier.py#L183) | — |
| POST | `/api/bonus-console/withdrawalNew/deletePayType` | Session | [delete_withdrawal_pay_type](../app/api/v1/cashier.py#L193) | — |
| POST | `/api/pay/add/utr` | Session | [add_utr](../app/api/v1/cashier.py#L146) | — |
| POST | `/api/pay/deposit/info2` | Public | [get_deposit_info](../app/api/v1/cashier.py#L114) | — |
| POST | `/api/pay/deposit/info3` | Public | [get_deposit_info](../app/api/v1/cashier.py#L114) | — |
| GET | `/api/pay/deposit/qr/{filename}` | Public | [get_deposit_qr](../app/api/v1/cashier.py#L120) | hidden from OpenAPI |
| POST | `/api/pay/scrNew/createscr` | Session | [create_deposit_order](../app/api/v1/cashier.py#L128) | — |
| POST | `/api/pay/slow/cancel` | Session | [cancel_withdrawal](../app/api/v1/cashier.py#L269) | — |
| POST | `/api/pay/speedup` | Session | [speedup_withdrawal](../app/api/v1/cashier.py#L259) | — |
| GET | `/api/pay/vault/info` | Session | [get_vault_info](../app/api/v1/cashier.py#L298) | — |
| POST | `/api/pay/vault/transfer-in` | Session | [transfer_to_vault](../app/api/v1/cashier.py#L307) | — |
| POST | `/api/pay/vault/transfer-out` | Session | [transfer_from_vault](../app/api/v1/cashier.py#L318) | — |
| POST | `/api/pay/withdrawal/apply/create` | Session + step-up token | [apply_withdrawal](../app/api/v1/cashier.py#L204) | — |
| POST | `/api/pay/withdrawal/info` | Session | [get_withdrawal_info](../app/api/v1/cashier.py#L174) | — |
| POST | `/api/payments/stub/webhook` | Stub signature | [stub_payment_webhook](../app/api/v1/cashier.py#L41) | hidden from OpenAPI |
| GET | `/api/wallet/balance` | Session | [wallet_balance](../app/api/v1/cashier.py#L69) | — |
| POST | `/api/withdrawals` | Session + step-up token | [apply_withdrawal](../app/api/v1/cashier.py#L204) | — |
| GET | `/api/withdrawals/history` | Session | [withdrawal_history](../app/api/v1/cashier.py#L96) | — |
| GET | `/api/withdrawals/{withdrawal_id}` | Session | [withdrawal_detail](../app/api/v1/cashier.py#L103) | — |

### Games

| Method | Path | Access | Handler | Notes |
|---|---|---|---|---|
| POST | `/api/bonus-console/JILI/singleWallet/LoginWithoutRedirect` | Unimplemented handler | [direct_provider_launch](../app/api/v1/games.py#L85) | HTTP 501 |
| POST | `/api/bonus-console/awc/createMember` | Unimplemented handler | [direct_provider_launch](../app/api/v1/games.py#L85) | HTTP 501 |
| POST | `/api/bonus-console/awc/login` | Unimplemented handler | [direct_provider_launch](../app/api/v1/games.py#L85) | HTTP 501 |
| POST | `/api/bonus-console/bf/launchGame` | Unimplemented handler | [direct_provider_launch](../app/api/v1/games.py#L85) | HTTP 501 |
| POST | `/api/bonus-console/evo/login` | Unimplemented handler | [direct_provider_launch](../app/api/v1/games.py#L85) | HTTP 501 |
| POST | `/api/bonus-console/pg/getLaunchURLHTML` | Unimplemented handler | [direct_provider_launch](../app/api/v1/games.py#L85) | HTTP 501 |
| POST | `/api/bonus-console/png/loginUrl` | Unimplemented handler | [direct_provider_launch](../app/api/v1/games.py#L85) | HTTP 501 |
| POST | `/api/bonus-console/pp/game/url` | Unimplemented handler | [direct_provider_launch](../app/api/v1/games.py#L85) | HTTP 501 |
| POST | `/api/bonus-console/wallet/balance` | Disabled handler | [s2s_get_balance](../app/api/v1/games.py#L92) | — |
| POST | `/api/bonus-console/wallet/credit` | Disabled handler | [s2s_credit_win](../app/api/v1/games.py#L108) | — |
| POST | `/api/bonus-console/wallet/debit` | Disabled handler | [s2s_debit_wager](../app/api/v1/games.py#L100) | — |
| POST | `/api/get/game/list` | Public | [get_game_list](../app/api/v1/games.py#L17) | — |
| POST | `/api/home/res/load/home/banners` | Public | [get_home_banners](../app/api/v1/games.py#L48) | — |
| POST | `/api/home/res/load/home/group/config` | Public | [get_home_group_config](../app/api/v1/games.py#L29) | — |
| POST | `/api/og/game/url` | Unimplemented handler | [launch_game](../app/api/v1/games.py#L73) | HTTP 501 |

### Bets

| Method | Path | Access | Handler | Notes |
|---|---|---|---|---|
| POST | `/api/account/bets/hist` | Session | [get_bet_history](../app/api/v1/bets.py#L27) | — |
| POST | `/api/account/bets/hist2` | Session | [get_bet_history](../app/api/v1/bets.py#L27) | — |
| POST | `/api/account/my/orders` | Session | [get_my_financial_orders](../app/api/v1/bets.py#L55) | — |
| POST | `/api/account/show/order` | Session | [show_order_detail](../app/api/v1/bets.py#L108) | — |

### Fantasy

| Method | Path | Access | Handler | Notes |
|---|---|---|---|---|
| GET | `/api/merchant/v2/lobby-card` | Public | [get_lobby_cards](../app/api/v1/fantasy.py#L36) | — |
| POST | `/api/merchant/v2/lobby-card` | Session | [join_fantasy_contest](../app/api/v1/fantasy.py#L45) | — |
| GET | `/api/merchant/v2/lobby-card/public` | Public | [get_lobby_cards](../app/api/v1/fantasy.py#L36) | — |
| GET | `/api/merchant/v3/lobby/public` | Public | [get_public_cricket_lobby](../app/api/v1/fantasy.py#L17) | — |
| POST | `/api/og/game/dream11/free-pass/spin` | Session | [spin_free_pass](../app/api/v1/fantasy.py#L55) | — |

### Vip

| Method | Path | Access | Handler | Notes |
|---|---|---|---|---|
| POST | `/api/vip/col/vip/reward` | Session | [claim_vip_reward](../app/api/v1/vip.py#L44) | — |
| POST | `/api/vip/get/vip/reward` | Session | [get_vip_rewards](../app/api/v1/vip.py#L31) | — |
| POST | `/api/vip/getVipLevel` | Session | [get_user_vip_level](../app/api/v1/vip.py#L16) | — |
| POST | `/api/vip/getVipLevelConfig` | Public | [get_vip_level_config](../app/api/v1/vip.py#L25) | — |
| POST | `/api/vip/moneyPot/claim` | Session | [claim_moneypot](../app/api/v1/vip.py#L63) | — |
| POST | `/api/vip/moneyPot/info` | Session | [get_moneypot_info](../app/api/v1/vip.py#L54) | — |

### Mail

| Method | Path | Access | Handler | Notes |
|---|---|---|---|---|
| POST | `/api/account/claimMailReward` | Session | [claim_mail_reward](../app/api/v1/mail.py#L79) | — |
| POST | `/api/col/item` | Session | [claim_bag_item](../app/api/v1/mail.py#L107) | — |
| POST | `/api/mail/read` | Session | [mark_mail_read](../app/api/v1/mail.py#L52) | — |
| POST | `/api/mail/urc` | Session | [get_unread_count](../app/api/v1/mail.py#L66) | — |
| POST | `/api/mail/vt/list` | Session | [get_mail_list](../app/api/v1/mail.py#L22) | — |

### Festivals

| Method | Path | Access | Handler | Notes |
|---|---|---|---|---|
| POST | `/api/diwali/y2/dhanteras/claim` | Session | [claim_dhanteras_reward](../app/api/v1/festivals.py#L24) | — |
| POST | `/api/diwali/y2/info` | Public | [get_diwali_info](../app/api/v1/festivals.py#L13) | — |
| POST | `/api/diya/info` | Public | [get_diya_info](../app/api/v1/festivals.py#L44) | — |
| POST | `/api/ganesh/blessings/claim` | Session | [claim_ganesh_blessing](../app/api/v1/festivals.py#L39) | — |
| POST | `/api/ganesh/blessings/gnbinfo` | Public | [get_ganesh_blessings_info](../app/api/v1/festivals.py#L29) | — |
| POST | `/api/navaratri/info` | Public | [get_navaratri_info](../app/api/v1/festivals.py#L53) | — |

### Telemetry

| Method | Path | Access | Handler | Notes |
|---|---|---|---|---|
| POST | `/api/push/send/item` | Public | [send_push_item](../app/api/v1/telemetry.py#L24) | — |
| POST | `/api/push/subscribe2` | Public | [subscribe_push_notifications](../app/api/v1/telemetry.py#L19) | — |
| GET | `/bpi/event/pwa` | Public | [log_pwa_event](../app/api/v1/telemetry.py#L10) | — |
| POST | `/bpi/event/pwa` | Public | [log_pwa_event](../app/api/v1/telemetry.py#L10) | — |

### Compliance

| Method | Path | Access | Handler | Notes |
|---|---|---|---|---|
| POST | `/api/compliance/jurisdiction-check` | Public | [jurisdiction_check](../app/api/v1/compliance.py#L105) | — |
| POST | `/api/compliance/limits` | Session | [set_responsible_limits](../app/api/v1/compliance.py#L23) | — |
| POST | `/api/compliance/self-exclusion` | Session | [self_exclusion](../app/api/v1/compliance.py#L59) | — |
| POST | `/api/compliance/verify-age` | Session | [verify_age](../app/api/v1/compliance.py#L93) | — |

### Admin

| Method | Path | Access | Handler | Notes |
|---|---|---|---|---|
| GET | `/api/admin/deposits` | Operator `payments.read` | [list_deposits](../app/api/v1/admin.py#L102) | — |
| GET | `/api/admin/deposits/pending` | Operator `payments.read` | [get_pending_deposits](../app/api/v1/admin.py#L134) | — |
| POST | `/api/admin/deposits/verify-utr` | Operator `deposits.review` + password/TOTP | [verify_deposit_utr](../app/api/v1/admin.py#L143) | — |
| GET | `/api/admin/market-analysis` | Operator `reports.read` | [get_market_analysis](../app/api/v1/admin.py#L34) | — |
| GET | `/api/admin/payment-methods` | Operator `payments.read` | [list_payment_methods](../app/api/v1/admin.py#L51) | — |
| POST | `/api/admin/payment-methods` | Operator `payments.methods.write` | [create_payment_method](../app/api/v1/admin.py#L56) | — |
| DELETE | `/api/admin/payment-methods/{method_id}` | Operator `payments.methods.write` | [delete_payment_method](../app/api/v1/admin.py#L77) | — |
| PUT | `/api/admin/payment-methods/{method_id}` | Operator `payments.methods.write` | [update_payment_method](../app/api/v1/admin.py#L63) | — |
| PATCH | `/api/admin/payment-methods/{method_id}/status` | Operator `payments.methods.write` | [set_payment_method_status](../app/api/v1/admin.py#L70) | — |
| GET | `/api/admin/stats` | Operator `reports.read` | [get_system_stats](../app/api/v1/admin.py#L300) | — |
| GET | `/api/admin/transactions` | Operator `payments.read` | [list_transactions](../app/api/v1/admin.py#L110) | — |
| GET | `/api/admin/users` | Operator `users.read` | [list_users](../app/api/v1/admin.py#L84) | — |
| POST | `/api/admin/users/status` | Operator `users.status` + password/TOTP | [update_user_status](../app/api/v1/admin.py#L124) | — |
| GET | `/api/admin/users/{user_id}` | Operator `users.read` | [get_user](../app/api/v1/admin.py#L97) | — |
| POST | `/api/admin/wallet/adjust` | Operator `wallet.adjust` + password/TOTP | [adjust_wallet](../app/api/v1/admin.py#L118) | — |
| GET | `/api/admin/withdrawals` | Operator `payments.read` | [get_pending_withdrawals](../app/api/v1/admin.py#L173) | — |
| GET | `/api/admin/withdrawals/pending` | Operator `payments.read` | [get_pending_withdrawals](../app/api/v1/admin.py#L173) | — |
| POST | `/api/admin/withdrawals/review` | Operator `withdrawals.review` + password/TOTP | [review_withdrawal](../app/api/v1/admin.py#L210) | — |
| GET | `/api/admin/withdrawals/{order_id}` | Operator `payments.read` | [get_withdrawal_detail](../app/api/v1/admin.py#L205) | — |
| POST | `/api/admin/withdrawals/{order_id}/approve` | Operator `withdrawals.review` + password/TOTP | [approve_withdrawal](../app/api/v1/admin.py#L251) | — |
| POST | `/api/admin/withdrawals/{order_id}/failed` | Operator `withdrawals.review` + password/TOTP | [fail_withdrawal](../app/api/v1/admin.py#L288) | — |
| POST | `/api/admin/withdrawals/{order_id}/mark-paid` | Operator `withdrawals.pay` + password/TOTP | [mark_withdrawal_paid](../app/api/v1/admin.py#L265) | — |
| POST | `/api/admin/withdrawals/{order_id}/processing` | Operator `withdrawals.process` + password/TOTP | [process_withdrawal](../app/api/v1/admin.py#L279) | — |
| POST | `/api/admin/withdrawals/{order_id}/reject` | Operator `withdrawals.review` + password/TOTP | [reject_withdrawal](../app/api/v1/admin.py#L258) | — |

### Cricket

| Method | Path | Access | Handler | Notes |
|---|---|---|---|---|
| POST | `/api/cricket/bet` | Session | [place_cricket_bet](../app/api/v1/cricket.py#L216) | — |
| POST | `/api/cricket/bet/calculate` | Public | [calculate_cricket_bet](../app/api/v1/cricket.py#L194) | — |
| POST | `/api/cricket/bets` | Session | [submit_exchange_bet](../app/api/v1/cricket.py#L72) | Exchange flag |
| GET | `/api/cricket/bets/my` | Session | [exchange_history](../app/api/v1/cricket.py#L84) | Exchange flag |
| POST | `/api/cricket/demo/bets` | Session | [place_demo_cricket_bet](../app/api/v1/cricket.py#L157) | — |
| GET | `/api/cricket/demo/match` | Public | [get_demo_cricket_match](../app/api/v1/cricket.py#L151) | — |
| POST | `/api/cricket/markets/{market_id}/settle` | Operator `cricket.settle` | [finalize_exchange_market](../app/api/v1/cricket.py#L90) | Exchange flag |
| POST | `/api/cricket/markets/{market_id}/void` | Operator `cricket.settle` | [void_exchange_market](../app/api/v1/cricket.py#L96) | Exchange flag |
| GET | `/api/cricket/match/{match_id}` | Public | [get_match_detail](../app/api/v1/cricket.py#L177) | — |
| GET | `/api/cricket/match/{match_id}/exposure` | Session | [get_cricket_exposure](../app/api/v1/cricket.py#L200) | — |
| GET | `/api/cricket/match/{match_id}/fantasy` | Public | [get_cricket_fantasy_data](../app/api/v1/cricket.py#L210) | — |
| GET | `/api/cricket/match/{match_id}/prediction` | Public | [get_cricket_prediction](../app/api/v1/cricket.py#L188) | — |
| GET | `/api/cricket/matches` | Public | [get_cricket_matches](../app/api/v1/cricket.py#L130) | — |
| GET | `/api/cricket/matches/all` | Public | [list_provider_matches](../app/api/v1/cricket.py#L143) | — |
| GET | `/api/cricket/matches/completed` | Public | [list_provider_matches](../app/api/v1/cricket.py#L143) | — |
| GET | `/api/cricket/matches/live` | Public | [list_provider_matches](../app/api/v1/cricket.py#L143) | — |
| GET | `/api/cricket/matches/today` | Public | [list_provider_matches](../app/api/v1/cricket.py#L143) | — |
| GET | `/api/cricket/matches/tomorrow` | Public | [list_provider_matches](../app/api/v1/cricket.py#L143) | — |
| GET | `/api/cricket/matches/{match_id}/markets` | Public | [exchange_markets](../app/api/v1/cricket.py#L60) | Exchange flag |
| GET | `/api/cricket/my-bets` | Session | [get_my_cricket_bets](../app/api/v1/cricket.py#L250) | — |
| POST | `/api/cricket/sync` | Operator `cricket.sync` | [sync_cricket_matches](../app/api/v1/cricket.py#L270) | — |

### Cricket exchange stream and book

| Method | Path | Access | Handler | Notes |
|---|---|---|---|---|
| GET | `/api/cricket/exchange/markets/{match_id}/book` | Public | [get_exchange_book](../app/services/cricket_live_stream.py#L404) | — |
| GET | `/api/cricket/exchange/stream` | Session | [stream_exchange_events](../app/services/cricket_live_stream.py#L410) | — |

### Lottery

| Method | Path | Access | Handler | Notes |
|---|---|---|---|---|
| POST | `/api/v1/lottery/bet` | Session | [place_lottery_bet](../app/api/v1/lottery.py#L90) | — |
| GET | `/api/v1/lottery/changlong` | Public | [get_changlong_streaks](../app/api/v1/lottery.py#L138) | — |
| POST | `/api/v1/lottery/cron/tick` | Cron secret | [lottery_cron_tick](../app/api/v1/lottery.py#L32) | compatibility response only |
| GET | `/api/v1/lottery/current-period` | Public | [get_current_period](../app/api/v1/lottery.py#L72) | — |
| GET | `/api/v1/lottery/history` | Public | [get_lottery_history](../app/api/v1/lottery.py#L119) | — |
| GET | `/api/v1/lottery/metrics` | Monitoring token | [worker_metrics](../app/api/v1/lottery.py#L62) | hidden from OpenAPI |
| GET | `/api/v1/lottery/my-bets` | Session | [get_my_lottery_bets](../app/api/v1/lottery.py#L144) | — |
| GET | `/api/v1/lottery/trend` | Public | [get_lottery_trend](../app/api/v1/lottery.py#L129) | — |

### Activity

| Method | Path | Access | Handler | Notes |
|---|---|---|---|---|
| GET | `/api/v1/activity/attendance` | Session | [get_attendance_status](../app/api/v1/activity.py#L22) | — |
| POST | `/api/v1/activity/attendance/checkin` | Session | [daily_checkin](../app/api/v1/activity.py#L31) | — |
| POST | `/api/v1/activity/redeem-code` | Session | [redeem_gift_code](../app/api/v1/activity.py#L50) | — |
| POST | `/api/v1/activity/spin-wheel` | Session | [spin_lucky_wheel](../app/api/v1/activity.py#L40) | — |

### Promotion

| Method | Path | Access | Handler | Notes |
|---|---|---|---|---|
| POST | `/api/v1/promotion/claim` | Session | [claim_commission](../app/api/v1/promotion.py#L33) | — |
| GET | `/api/v1/promotion/subordinates` | Session | [get_subordinates](../app/api/v1/promotion.py#L24) | — |
| GET | `/api/v1/promotion/summary` | Session | [get_promotion_summary](../app/api/v1/promotion.py#L15) | — |

### Live wins

| Method | Path | Access | Handler | Notes |
|---|---|---|---|---|
| GET | `/api/live-wins` | Public | [recent_live_wins](../app/api/v1/live_wins.py#L31) | — |
| GET | `/api/live-wins/stream` | Public | [live_wins_stream](../app/api/v1/live_wins.py#L37) | — |

### Mini roulette

| Method | Path | Access | Handler | Notes |
|---|---|---|---|---|
| GET | `/api/v1/mini-roulette/admin/review-queue` | Operator `roulette.read` | [review_queue](../app/api/v1/mini_roulette.py#L171) | — |
| POST | `/api/v1/mini-roulette/admin/rounds/{round_id}/refund` | Operator `roulette.refund` | [refund_round](../app/api/v1/mini_roulette.py#L162) | — |
| POST | `/api/v1/mini-roulette/commitments` | Session | [issue_commitment](../app/api/v1/mini_roulette.py#L118) | — |
| GET | `/api/v1/mini-roulette/config` | Public | [game_config](../app/api/v1/mini_roulette.py#L59) | — |
| GET | `/api/v1/mini-roulette/rounds/active` | Session | [active_round](../app/api/v1/mini_roulette.py#L126) | — |
| GET | `/api/v1/mini-roulette/rounds/{round_id}` | Session | [get_round](../app/api/v1/mini_roulette.py#L142) | — |
| GET | `/api/v1/mini-roulette/rounds/{round_id}/proof` | Session | [get_proof](../app/api/v1/mini_roulette.py#L153) | — |
| POST | `/api/v1/mini-roulette/spins` | Session | [spin](../app/api/v1/mini_roulette.py#L133) | — |
| GET | `/api/v1/mini-roulette/state` | Session | [game_state](../app/api/v1/mini_roulette.py#L100) | — |

### Road crossing

| Method | Path | Access | Handler | Notes |
|---|---|---|---|---|
| POST | `/api/v1/road-crossing/admin/pause` | Operator `road.configure` | [pause_admin_wagering](../app/api/v1/road_crossing.py#L278) | — |
| GET | `/api/v1/road-crossing/admin/resolutions` | Operator `road.read` | [admin_resolutions](../app/api/v1/road_crossing.py#L305) | — |
| POST | `/api/v1/road-crossing/admin/resolutions/{resolution_id}/approve` | Operator `road.resolve` | [approve_admin_resolution](../app/api/v1/road_crossing.py#L314) | — |
| GET | `/api/v1/road-crossing/admin/reviews` | Operator `road.read` | [admin_reviews](../app/api/v1/road_crossing.py#L283) | — |
| POST | `/api/v1/road-crossing/admin/rounds/{round_id}/resolution-request` | Operator `road.resolve` | [request_admin_resolution](../app/api/v1/road_crossing.py#L293) | — |
| GET | `/api/v1/road-crossing/admin/rulesets` | Operator `road.read` | [admin_rulesets](../app/api/v1/road_crossing.py#L252) | — |
| POST | `/api/v1/road-crossing/admin/rulesets/{ruleset_id}/approve` | Operator `road.configure` | [approve_admin_ruleset](../app/api/v1/road_crossing.py#L272) | — |
| POST | `/api/v1/road-crossing/admin/rulesets/{ruleset_id}/submit` | Operator `road.configure` | [submit_admin_ruleset](../app/api/v1/road_crossing.py#L266) | — |
| POST | `/api/v1/road-crossing/commitments` | Session | [new_commitment](../app/api/v1/road_crossing.py#L153) | — |
| GET | `/api/v1/road-crossing/config` | Session | [get_config](../app/api/v1/road_crossing.py#L100) | — |
| POST | `/api/v1/road-crossing/free/commitments` | Session | [new_free_commitment](../app/api/v1/road_crossing.py#L118) | — |
| POST | `/api/v1/road-crossing/free/rounds/{round_id}/advance` | Session | [advance_free_round](../app/api/v1/road_crossing.py#L137) | — |
| POST | `/api/v1/road-crossing/free/rounds/{round_id}/play` | Session | [play_free_round](../app/api/v1/road_crossing.py#L128) | — |
| POST | `/api/v1/road-crossing/free/rounds/{round_id}/stop` | Session | [stop_free_round](../app/api/v1/road_crossing.py#L145) | — |
| GET | `/api/v1/road-crossing/history` | Session | [rounds_history](../app/api/v1/road_crossing.py#L233) | — |
| GET | `/api/v1/road-crossing/live-wins` | Session | [recent_road_wins](../app/api/v1/road_crossing.py#L243) | — |
| GET | `/api/v1/road-crossing/rounds/{round_id}` | Session | [get_round](../app/api/v1/road_crossing.py#L203) | — |
| POST | `/api/v1/road-crossing/rounds/{round_id}/advance` | Session | [advance_round](../app/api/v1/road_crossing.py#L173) | — |
| POST | `/api/v1/road-crossing/rounds/{round_id}/cashout` | Session | [cashout_round](../app/api/v1/road_crossing.py#L183) | — |
| POST | `/api/v1/road-crossing/rounds/{round_id}/play` | Session | [play_round](../app/api/v1/road_crossing.py#L163) | — |
| GET | `/api/v1/road-crossing/rounds/{round_id}/proof` | Session | [round_proof](../app/api/v1/road_crossing.py#L219) | — |
| POST | `/api/v1/road-crossing/rounds/{round_id}/return` | Session | [return_round_stake](../app/api/v1/road_crossing.py#L193) | — |
| GET | `/api/v1/road-crossing/state` | Session | [get_state](../app/api/v1/road_crossing.py#L109) | — |

### Aviator

| Method | Path | Access | Handler | Notes |
|---|---|---|---|---|
| POST | `/api/aviator/auto-bet` | Session | [set_auto_bet](../app/services/aviator_games.py#L1620) | — |
| POST | `/api/aviator/bet` | Session | [place_bet](../app/services/aviator_games.py#L1599) | — |
| POST | `/api/aviator/cancel` | Session | [cancel_bet](../app/services/aviator_games.py#L1607) | — |
| POST | `/api/aviator/cashout` | Session | [cashout](../app/services/aviator_games.py#L1614) | — |
| GET | `/api/aviator/history` | Session | [aviator_history](../app/services/aviator_games.py#L1675) | — |
| GET | `/api/aviator/me` | Session | [aviator_me](../app/services/aviator_games.py#L1669) | — |
| GET | `/api/aviator/my-bets` | Session | [my_bets](../app/services/aviator_games.py#L1702) | — |
| GET | `/api/aviator/projection/metrics` | Operator `reports.read` | [aviator_projection_metrics](../app/services/aviator_games.py#L1686) | — |
| GET | `/api/aviator/round/{round_id}/verify` | Session | [verify_round](../app/services/aviator_games.py#L1740) | — |
| GET | `/api/aviator/rounds/recent` | Session | [aviator_recent_rounds](../app/services/aviator_games.py#L1697) | — |
| GET | `/api/aviator/state` | Session | [get_state](../app/services/aviator_games.py#L1664) | — |
| GET | `/api/aviator/top` | Session | [top_wins](../app/services/aviator_games.py#L1727) | — |
| WS | `/api/aviator/ws` | Aviator ticket, Origin checked when supplied | [aviator_ws_api](../app/services/aviator_games.py#L1942) | mounted with Aviator REST router |
| GET | `/api/aviator/ws-ticket` | Session | [aviator_ws_ticket](../app/services/aviator_games.py#L84) | — |
| WS | `/ws/aviator` | Aviator ticket, Origin checked when supplied | [aviator_ws_root](../app/services/aviator_games.py#L1947) | API compatibility flag |

### Generic sockets and tickets

| Method | Path | Access | Handler | Notes |
|---|---|---|---|---|
| GET | `/api/ws-ticket` | Session | [issue_generic_ws_ticket](../app/websocket/endpoint.py#L36) | — |
| WS | `/ws` | Origin + scoped socket ticket | [websocket_endpoint](../app/websocket/endpoint.py#L234) | API compatibility flag |

## Dedicated WebSocket gateway

### Gateway entry point

| Method | Path | Access | Handler | Notes |
|---|---|---|---|---|
| GET | `/health` | Public | [health](../app/ws_main.py#L45) | — |
| GET | `/metrics` | Monitoring token | [metrics](../app/ws_main.py#L57) | — |
| GET | `/ready` | Public | [ready](../app/ws_main.py#L51) | — |
| GET | `/readyz` | Public | [ready](../app/ws_main.py#L51) | — |

### Generic sockets and tickets

| Method | Path | Access | Handler | Notes |
|---|---|---|---|---|
| WS | `/ws` | Origin + scoped socket ticket | [dedicated_gateway_endpoint](../app/websocket/endpoint.py#L240) | — |

## Mount and compatibility details

- FastAPI serves `/docs`, `/docs/oauth2-redirect`, `/redoc`, and `/openapi.json` in development and staging. The main app disables them in production. The dedicated gateway disables docs in every environment. [API entry point](../app/main.py) and [gateway entry point](../app/ws_main.py).
- `settings.API_V1_STR` defaults to `/api` and prefixes selected routers. Other routers declare full paths such as `/api/v1/lottery` and `/bpi/event/pwa`. [Settings](../app/config.py) and [mount table](../app/main.py#L215).
- `API_WEBSOCKET_ROUTES_ENABLED` controls the top-level API aliases `/ws` and `/ws/aviator`. `/api/aviator/ws` remains mounted through the Aviator router. [API mounts](../app/main.py#L59) and [Aviator sockets](../app/services/aviator_games.py#L1941).
- The separate live-score SSE handler would serve `/api/cricket/live/stream` under its suggested mount. The app mounts the cricket exchange stream router only. [Cricket SSE routes](../app/services/cricket_live_stream.py#L517), [API mounts](../app/main.py#L228).
- The frontend references `/api/cricket/exchange/orders` and `/api/cricket/exchange/orders/{orderId}/cancel`, which have no mounted FastAPI handlers. The separately gated house-wager router exposes `/api/cricket/bets` and its companion paths. [Frontend client](../frontend/src/services/cricketService.ts#L235), [cricket router](../app/api/v1/cricket.py).

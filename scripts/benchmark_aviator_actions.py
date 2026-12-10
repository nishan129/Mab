"""Benchmark Aviator action service calls against a disposable PostgreSQL database.

Set AVIATOR_BENCH_DATABASE_URL to a throwaway database whose name contains
"bench" or "test". The script creates and removes one synthetic user and data.
It does not connect to production URLs.
"""
import concurrent.futures
import os
import statistics
import time
import uuid
from datetime import datetime, timedelta
from decimal import Decimal
from urllib.parse import urlparse

bench_url = os.environ.get("AVIATOR_BENCH_DATABASE_URL", "")
if not bench_url or not any(tag in urlparse(bench_url).path.lower() for tag in ("bench", "test")):
    raise SystemExit("Set AVIATOR_BENCH_DATABASE_URL to a disposable PostgreSQL database named with 'bench' or 'test'.")
os.environ["DATABASE_URL"] = bench_url
os.environ.setdefault("SECRET_KEY", "aviator-benchmark-only-secret-key-change-me")
os.environ.setdefault("WITHDRAWAL_ENCRYPTION_KEY", "aviator-benchmark-only-encryption-key")
os.environ["TESTING"] = "true"
os.environ["ENVIRONMENT"] = "development"

from sqlalchemy import delete, select  # noqa: E402

from app.database import Base, SessionLocal, engine  # noqa: E402
from app.models import AviatorAction, AviatorBet, AviatorGameState, AviatorRound, User, Wallet, WalletLedger  # noqa: E402
from app.services import aviator_games  # noqa: E402


def percentiles(samples):
    ordered = sorted(samples)
    def at(p):
        return round(ordered[min(len(ordered) - 1, int((len(ordered) - 1) * p))], 3)
    return {"p50_ms": at(.50), "p95_ms": at(.95), "p99_ms": at(.99)}


def make_key():
    return uuid.uuid4().hex + uuid.uuid4().hex[:16]


def main():
    if engine.dialect.name != "postgresql":
        raise SystemExit("The Aviator lock and concurrency benchmark requires PostgreSQL.")
    iterations = max(20, int(os.getenv("AVIATOR_BENCH_ITERATIONS", "100")))
    concurrency = max(2, int(os.getenv("AVIATOR_BENCH_CONCURRENCY", "10")))
    Base.metadata.create_all(engine)
    user_id = None
    starting_round = int(time.time()) * 100 + uuid.uuid4().int % 80
    now = datetime.utcnow()
    with SessionLocal() as db:
        user = User(mobile=f"avb{uuid.uuid4().hex[:17]}", nickname="Aviator Bench",
                    role="PLAYER", status="ACTIVE", age_verified=True, state="Maharashtra")
        db.add(user)
        db.flush()
        user_id = user.id
        db.add(Wallet(user_id=user_id, cash_balance=Decimal("100000.00")))
        db.add(AviatorGameState(id=1, round_id=starting_round, phase="WAITING",
            crash=Decimal("100.00"), phase_started_at=now,
            phase_ends_at=now + timedelta(seconds=60), flight_started_at=None,
            bot_bets=[], updated_at=now))
        db.commit()

    aviator_games._check_rate_limit = lambda *_args: None
    samples = {action: [] for action in ("bet", "cancel", "cashout")}
    try:
        for index in range(iterations):
            round_id = starting_round + index * 3 + 1
            action = ("bet", "cancel", "cashout")[index % 3]
            with SessionLocal() as db:
                state = db.get(AviatorGameState, 1)
                state.round_id = round_id
                state.crash = Decimal("100.00")
                state.phase_started_at = datetime.utcnow()
                state.phase_ends_at = datetime.utcnow() + timedelta(seconds=60)
                state.flight_started_at = None
                amount = Decimal("1.00")
                wallet = db.execute(select(Wallet).where(Wallet.user_id == user_id).with_for_update()).scalars().one()
                if action == "bet":
                    state.phase = "WAITING"
                    hint_phase = state.phase
                    data = {"t": "bet", "slot": 1, "amount": "1.00", "idempotency_key": make_key()}
                else:
                    bet_round = round_id + 1 if action == "cancel" else round_id
                    queued = action == "cancel"
                    state.phase = "FLYING"
                    hint_phase = state.phase
                    state.flight_started_at = datetime.utcnow() - timedelta(seconds=1)
                    bet = AviatorBet(user_id=user_id, round_id=bet_round, panel=1, amount=amount,
                        payout=Decimal("0.00"), auto_bet=False,
                        status="queued" if queued else "active", created_at=datetime.utcnow())
                    db.add(bet)
                    db.flush()
                    before = Decimal(wallet.cash_balance)
                    wallet.cash_balance = before - amount
                    txid = f"bench:{uuid.uuid4().hex}"
                    db.add(WalletLedger(user_id=user_id, wallet_id=wallet.id, transaction_id=txid,
                        field="cash_balance", entry_type="BET_DEBIT", amount=-amount,
                        balance_before=before, balance_after=before - amount,
                        reference_type="AVIATOR_BET", reference_id=str(bet.id), idempotency_key=txid))
                    data = {"t": action, "slot": 1, "idempotency_key": make_key()}
                db.commit()
            started = time.perf_counter()
            result = aviator_games._act(user_id, data, {"phase": hint_phase, "rid": round_id})
            samples[action].append((time.perf_counter() - started) * 1000)
            if not result.get("ok"):
                raise RuntimeError(f"Benchmark action failed: {action}: {result}")

        concurrent = {}
        for action_index, action in enumerate(("bet", "cancel", "cashout")):
            round_id = starting_round + iterations * 3 + 1 + action_index * 3
            idem = make_key()
            with SessionLocal() as db:
                state = db.get(AviatorGameState, 1)
                state.round_id = round_id
                state.phase = "WAITING" if action == "bet" else "FLYING"
                state.phase_ends_at = datetime.utcnow() + timedelta(seconds=60)
                state.flight_started_at = datetime.utcnow() - timedelta(seconds=1) if action == "cashout" else None
                state.crash = Decimal("100.00")
                hint_phase = state.phase
                if action != "bet":
                    bet = AviatorBet(user_id=user_id, round_id=round_id + (1 if action == "cancel" else 0),
                        panel=2, amount=Decimal("1.00"), payout=Decimal("0.00"), auto_bet=False,
                        status="queued" if action == "cancel" else "active", created_at=datetime.utcnow())
                    db.add(bet)
                    db.flush()
                    wallet = db.execute(select(Wallet).where(Wallet.user_id == user_id).with_for_update()).scalars().one()
                    before = Decimal(wallet.cash_balance)
                    wallet.cash_balance = before - Decimal("1.00")
                    txid = f"bench:{uuid.uuid4().hex}"
                    db.add(WalletLedger(user_id=user_id, wallet_id=wallet.id, transaction_id=txid,
                        field="cash_balance", entry_type="BET_DEBIT", amount=Decimal("-1.00"),
                        balance_before=before, balance_after=before - Decimal("1.00"),
                        reference_type="AVIATOR_BET", reference_id=str(bet.id), idempotency_key=txid))
                db.commit()
            request = {"t": action, "slot": 2, "idempotency_key": idem}
            if action == "bet": request["amount"] = "1.00"
            def invoke(_):
                start = time.perf_counter()
                result = aviator_games._act(user_id, request, {"phase": hint_phase, "rid": round_id})
                return (time.perf_counter() - start) * 1000, result
            with concurrent.futures.ThreadPoolExecutor(max_workers=concurrency) as pool:
                concurrent_results = list(pool.map(invoke, range(concurrency)))
            if not all(result == concurrent_results[0][1] and result.get("ok") for _, result in concurrent_results):
                raise RuntimeError(f"Concurrent {action} did not replay one idempotent result")
            concurrent[action] = percentiles([duration for duration, _ in concurrent_results])

        print("Aviator service action latency (milliseconds; excludes client network and WebSocket fanout)")
        for action in ("bet", "cancel", "cashout"):
            print(f"{action}: sequential={percentiles(samples[action])} concurrent={concurrent[action]}")
    finally:
        with SessionLocal() as db:
            db.execute(delete(AviatorAction).where(AviatorAction.user_id == user_id))
            db.execute(delete(AviatorBet).where(AviatorBet.user_id == user_id))
            db.execute(delete(WalletLedger).where(WalletLedger.user_id == user_id))
            db.execute(delete(Wallet).where(Wallet.user_id == user_id))
            db.execute(delete(AviatorGameState).where(AviatorGameState.id == 1))
            db.execute(delete(User).where(User.id == user_id))
            db.commit()
        engine.dispose()


if __name__ == "__main__":
    main()

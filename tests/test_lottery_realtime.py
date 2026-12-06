from datetime import datetime, timedelta
from decimal import Decimal
import uuid

from app.models.lottery import LotteryBet, LotteryPeriod
from app.models.user import User
from app.models.wallet import Wallet
from app.services.lottery_service import LotteryService


def test_tick_emits_official_result_and_private_settled_bet_event(db_session):
    user = User(mobile=f"919{uuid.uuid4().hex[:9]}", role="PLAYER", status="ACTIVE")
    db_session.add(user)
    db_session.flush()
    db_session.add(Wallet(user_id=user.id, cash_balance=Decimal("1000.00")))

    end_time = datetime.utcnow() - timedelta(seconds=1)
    period = LotteryPeriod(
        game_type="wingo_1min", issue_number=f"realtime-{uuid.uuid4().hex[:10]}",
        start_time=end_time - timedelta(minutes=1), end_time=end_time, status="SEALED",
    )
    db_session.add(period)
    db_session.flush()
    bet = LotteryBet(
        user_id=user.id, period_id=period.id, game_type=period.game_type,
        issue_number=period.issue_number, bet_type="NUMBER", bet_select="0",
        bet_amount=Decimal("10.00"), multiple=1, fee_amount=Decimal("0.20"),
        net_amount=Decimal("9.80"), status="PENDING",
    )
    db_session.add(bet)
    db_session.commit()

    events = LotteryService.tick(db_session)
    result = next(event for event in events if event.get("code") == "LOTTERY_RESULT"
                  and event["data"]["issueNumber"] == period.issue_number)
    private_bet_event = next(event for event in events if event.get("code") == "LOTTERY_BET_SETTLED"
                              and event.get("userId") == user.id)
    settled_bet = db_session.get(LotteryBet, bet.id)

    assert result["data"]["number"] is not None
    assert private_bet_event["data"]["result"]["issueNumber"] == period.issue_number
    assert private_bet_event["data"]["bet"]["betId"] == bet.id
    assert private_bet_event["data"]["bet"]["status"] in {"WON", "LOST"}
    assert private_bet_event["data"]["bet"]["status"] == settled_bet.status
    assert private_bet_event["data"]["bet"]["winAmount"] == float(settled_bet.win_amount)
    assert "userId" not in private_bet_event["data"]["bet"]

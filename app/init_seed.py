import logging
from datetime import datetime, timedelta
from sqlalchemy.orm import Session
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.models.user import User, UserCredential
from app.models.wallet import Wallet, WalletEntryType
from app.services.wallet_ledger_service import WalletLedgerService
from app.models.vip import VipLevel, UserVipProgress
from app.models.game import Game
from app.models.fantasy import FantasyMatch, FantasyContest
from app.models.activity import GiftCode
from app.core.security import get_password_hash
from app.services.game_service import GameService

logger = logging.getLogger(__name__)


def _seed_games(session: Session) -> int:
    """Insert missing catalog rows without replacing or duplicating existing games."""
    games = [
        Game(id="spribe_aviator", name="Aviator", provider="SPRIBE", category="CRASH", is_hot=True, rtp=97.0),
        Game(id="wingo_30s", name="Win Go 30s", provider="INTERNAL", category="LOTTERY", is_hot=True, rtp=98.0, icon_url="/images/games/wingo.webp"),
        Game(id="wingo_1min", name="Win Go 1Min", provider="INTERNAL", category="LOTTERY", is_hot=True, rtp=98.0, icon_url="/images/games/wingo.webp"),
        Game(id="wingo_3min", name="Win Go 3Min", provider="INTERNAL", category="LOTTERY", is_hot=False, rtp=98.0, icon_url="/images/games/wingo.webp"),
        Game(id="wingo_5min", name="Win Go 5Min", provider="INTERNAL", category="LOTTERY", is_hot=False, rtp=98.0, icon_url="/images/games/wingo.webp"),
        Game(id="k3_1min", name="K3 1Min", provider="INTERNAL", category="LOTTERY", is_hot=False, rtp=98.0, icon_url="/images/games/k3.webp"),
        Game(id="5d_1min", name="5D 1Min", provider="INTERNAL", category="LOTTERY", is_hot=False, rtp=98.0, icon_url="/images/games/5d.webp"),
    ]
    inserted = 0
    for game in games:
        if session.get(Game, game.id) is not None:
            continue
        try:
            with session.begin_nested():
                session.add(game)
                session.flush()
            inserted += 1
        except IntegrityError:
            # A concurrent seed may have inserted the same key. Preserve it.
            session.expire_all()
            if session.get(Game, game.id) is None:
                raise
    if inserted:
        logger.info("Seeded %s missing default game catalog entries", inserted)
    return inserted


def seed_database(session: Session):
    # 1. Seed VIP Levels
    vip_stmt = select(VipLevel).where(VipLevel.level == 1)
    if not session.execute(vip_stmt).scalars().first():
        vip_levels = [
            VipLevel(level=0, required_experience=0, level_up_bonus=0.0, daily_cashback_percent=0.0, monthly_cashback_percent=0.0, weekly_salary=0.0),
            VipLevel(level=1, required_experience=10000, level_up_bonus=10.0, daily_cashback_percent=0.5, monthly_cashback_percent=1.0, weekly_salary=0.0),
            VipLevel(level=2, required_experience=50000, level_up_bonus=50.0, daily_cashback_percent=0.6, monthly_cashback_percent=1.2, weekly_salary=50.0),
            VipLevel(level=3, required_experience=200000, level_up_bonus=200.0, daily_cashback_percent=0.7, monthly_cashback_percent=1.5, weekly_salary=150.0),
            VipLevel(level=4, required_experience=1000000, level_up_bonus=800.0, daily_cashback_percent=0.8, monthly_cashback_percent=2.0, weekly_salary=500.0),
            VipLevel(level=5, required_experience=5000000, level_up_bonus=3000.0, daily_cashback_percent=1.0, monthly_cashback_percent=2.5, weekly_salary=1500.0),
        ]
        session.add_all(vip_levels)
        session.flush()
        logger.info("Seeded VIP levels 0 to 5")

    # 2. Seed missing games independently; a partial catalog is valid.
    _seed_games(session)

    # 3. Seed Fantasy Cricket Matches
    match_stmt = select(FantasyMatch).where(FantasyMatch.match_id == "cricket_ind_aus_2026")
    if not session.execute(match_stmt).scalars().first():
        start_time = datetime.utcnow() + timedelta(hours=4)
        close_time = start_time - timedelta(minutes=15)
        match = FantasyMatch(
            match_id="cricket_ind_aus_2026",
            display_name="India vs Australia · 3rd ODI",
            competition_name="Bilateral Series 2026",
            home_team_name="India",
            home_team_code="IND",
            home_team_logo="/images/teams/ind.png",
            away_team_name="Australia",
            away_team_code="AUS",
            away_team_logo="/images/teams/aus.png",
            start_at=start_time,
            registration_closes_at=close_time,
            is_lineup_announced=True,
            status="UPCOMING"
        )
        session.add(match)
        session.flush()

        contest = FantasyContest(
            contest_id="pool_mega_100k",
            match_id=match.match_id,
            entry_fee=5.00,
            current_prize_pool=100000.00,
            max_prize_pool=250000.00,
            first_prize=25000.00,
            current_capacity=20000,
            filled_spots=14820,
            max_spots=50000
        )
        session.add(contest)
        session.flush()
        logger.info("Seeded fantasy cricket match and mega contest")

    # 4. Seed Default Admin User
    admin_stmt = select(User).where(User.mobile == "919999999999")
    if not session.execute(admin_stmt).scalars().first():
        admin = User(
            mobile="919999999999",
            nickname="SystemAdmin",
            role="ADMIN",
            status="ACTIVE",
            age_verified=True
        )
        session.add(admin)
        session.flush()

        admin_cred = UserCredential(
            user_id=admin.id,
            identity_type="PHONE_PASSWORD",
            identifier="919999999999",
            credential_hash=get_password_hash("AdminPassword123!")
        )
        session.add(admin_cred)

        admin_wallet = Wallet(user_id=admin.id)
        session.add(admin_wallet)
        session.flush()
        WalletLedgerService.credit(session, admin_wallet.id, "cash_balance", "100000.00",
            WalletEntryType.OPENING_BALANCE, f"seed:admin:{admin.id}", "ADMIN_SEED", str(admin.id))

        admin_vip = UserVipProgress(user_id=admin.id, current_level=5, current_experience=5000000)
        session.add(admin_vip)

        logger.info("Seeded administrator account (919999999999)")

    # 5. Seed BDG Gift Codes
    gift_stmt = select(GiftCode).where(GiftCode.code == "BDG2026")
    if not session.execute(gift_stmt).scalars().first():
        codes = [
            GiftCode(code="BDG2026", reward_amount=500.00, max_uses=5000),
            GiftCode(code="WELCOME100", reward_amount=100.00, max_uses=10000),
            GiftCode(code="LUCKY777", reward_amount=77.70, max_uses=2000),
        ]
        session.add_all(codes)
        session.flush()
        logger.info("Seeded initial promotional gift codes")

    GameService.ensure_internal_game_catalog(session)
    from app.services.road_crossing_service import ensure_default_ruleset
    ensure_default_ruleset(session)
    session.commit()

from datetime import datetime
from sqlalchemy import Column, Integer, BigInteger, String, Numeric, Float, Boolean, Date, DateTime, ForeignKey, Index, UniqueConstraint, Text
from sqlalchemy.orm import relationship
from app.database import Base


class CricketMatch(Base):
    __tablename__ = "cricket_matches"

    id = Column(String(64), primary_key=True)
    external_id = Column(String(64), nullable=True, index=True)
    category = Column(String(20), nullable=False, index=True)  # LIVE, TODAY, TOMORROW, COMPLETED
    tournament = Column(String(150), nullable=False)
    match_type = Column(String(20), default="T20")  # T20, ODI, TEST
    stadium = Column(String(150), nullable=False)
    stadium_image = Column(String(255), default="/images/stadiums/wankhede.jpg")
    start_time = Column(String(100), nullable=False)
    scheduled_at = Column(DateTime, nullable=True)
    status_text = Column(String(100), nullable=False)
    live_summary = Column(String(255), nullable=True)

    # Home Team
    home_code = Column(String(20), nullable=False)
    home_name = Column(String(100), nullable=False)
    home_logo = Column(String(255), nullable=False)
    home_flag = Column(String(10), default="🏏")
    home_score = Column(String(100), default="Yet to bat")

    # Away Team
    away_code = Column(String(20), nullable=False)
    away_name = Column(String(100), nullable=False)
    away_logo = Column(String(255), nullable=False)
    away_flag = Column(String(10), default="🏏")
    away_score = Column(String(100), default="Yet to bat")

    # Market 1: Toss Winner
    # Odds are null until a licensed provider supplies them. CricAPI has no odds feed.
    toss_home_odds = Column(Float, nullable=True)
    toss_away_odds = Column(Float, nullable=True)
    toss_status = Column(String(20), default="SUSPENDED", nullable=False)  # OPEN, SUSPENDED, SETTLED, VOID
    toss_winner = Column(String(20), nullable=True)

    # Market 2: Match Winner
    match_home_odds = Column(Float, nullable=True)
    match_away_odds = Column(Float, nullable=True)
    match_status = Column(String(20), default="SUSPENDED", nullable=False)  # OPEN, SUSPENDED, SETTLED, VOID
    match_winner = Column(String(20), nullable=True)

    is_live = Column(Boolean, default=False)
    is_completed = Column(Boolean, default=False)
    feed_misses = Column(Integer, nullable=False, server_default="0")
    fantasy_enabled = Column(Boolean, default=False, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # Relationship to user bets
    bets = relationship("CricketBet", back_populates="match", cascade="all, delete-orphan")


class CricketFantasySnapshot(Base):
    """Last verified CricketData fantasy payloads, cached across API workers."""
    __tablename__ = "cricket_fantasy_snapshots"

    match_id = Column(String(64), ForeignKey("cricket_matches.id", ondelete="CASCADE"), primary_key=True)
    squad_data = Column(Text, nullable=True)
    scorecard_data = Column(Text, nullable=True)
    points_data = Column(Text, nullable=True)
    last_errors = Column(Text, nullable=True)
    squad_synced_at = Column(DateTime, nullable=True)
    scorecard_synced_at = Column(DateTime, nullable=True)
    points_synced_at = Column(DateTime, nullable=True)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)
    match = relationship("CricketMatch")


class CricketKeyUsage(Base):
    """Only fingerprints are stored. Rows survive restarts and key reordering."""
    __tablename__ = "cricket_key_usage"
    day = Column(Date, primary_key=True)
    fingerprint = Column(String(64), primary_key=True)
    hits = Column(Integer, nullable=False, server_default="0")
    ceiling = Column(Integer, nullable=False, server_default="100")


class CricketProviderSyncState(Base):
    """Shared provider cooldown state so all app workers respect the API quota."""
    __tablename__ = "cricket_provider_sync_state"

    id = Column(Integer, primary_key=True)
    last_sync_at = Column(DateTime, nullable=True)
    last_discovery_at = Column(DateTime, nullable=True)
    next_sync_at = Column(DateTime, nullable=True)
    hits_today = Column(Integer, nullable=True)
    hits_limit = Column(Integer, nullable=True)


class CricketDemoMatchState(Base):
    """Persistent, fake-only state for the isolated CSK vs MI demo simulation."""
    __tablename__ = "cricket_demo_match_state"

    id = Column(String(64), primary_key=True)
    payload = Column(Text, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, nullable=False)


class CricketBet(Base):
    __tablename__ = "cricket_bets"

    id = Column(Integer, primary_key=True, autoincrement=True)
    bet_uuid = Column(String(64), unique=True, nullable=False, index=True)
    master_bet_id = Column(Integer, ForeignKey("bets.id", ondelete="SET NULL"), unique=True, nullable=True)
    user_id = Column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    match_id = Column(String(64), ForeignKey("cricket_matches.id", ondelete="CASCADE"), nullable=False, index=True)
    market_type = Column(String(20), nullable=False, index=True)  # TOSS_WINNER, MATCH_WINNER
    selected_team = Column(String(20), nullable=False)
    odds = Column(Float, nullable=False)
    bet_type = Column(String(8), nullable=False, default="BACK", server_default="BACK")  # BACK or LAY
    bet_amount = Column(Numeric(15, 2), nullable=False)
    liability = Column(Numeric(15, 2), nullable=False, default=0, server_default="0")
    potential_profit = Column(Numeric(15, 2), nullable=False, default=0, server_default="0")
    actual_profit_loss = Column(Numeric(15, 2), nullable=True)
    cash_stake = Column(Numeric(15, 2), default=0.00, nullable=False)
    bonus_stake = Column(Numeric(15, 2), default=0.00, nullable=False)
    win_amount = Column(Numeric(15, 2), default=0.00, nullable=False)
    refund_amount = Column(Numeric(15, 2), default=0.00, nullable=False)
    multiplier = Column(Float, default=0.0, nullable=False)
    status = Column(String(20), default="PENDING", nullable=False, index=True)  # PENDING, WON, LOST, REFUNDED
    winning_team = Column(String(20), nullable=True)
    idempotency_key = Column(String(128), nullable=True)
    ip_address = Column(String(45), nullable=True)
    placed_at = Column(DateTime, default=datetime.utcnow, index=True)
    settled_at = Column(DateTime, nullable=True)

    # Relationships
    user = relationship("User", backref="cricket_bets")
    match = relationship("CricketMatch", back_populates="bets")

    __table_args__ = (
        UniqueConstraint("user_id", "idempotency_key", name="uq_cricket_bet_user_idempotency"),
        Index("idx_cricket_bets_user_status", "user_id", "status"),
        Index("idx_cricket_bets_match_market", "match_id", "market_type"),
    )

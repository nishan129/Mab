from datetime import datetime
from sqlalchemy import Column, BigInteger, String, Numeric, Boolean, Integer, DateTime, ForeignKey, Text
from sqlalchemy.orm import relationship
from app.model_base import Base


class FantasyMatch(Base):
    __tablename__ = "fantasy_matches"

    match_id = Column(String(64), primary_key=True)
    display_name = Column(String(255), nullable=False)
    competition_name = Column(String(150), nullable=False)
    home_team_name = Column(String(100), nullable=False)
    home_team_code = Column(String(20), nullable=False)  # IND
    home_team_logo = Column(String(255), nullable=True)
    away_team_name = Column(String(100), nullable=False)
    away_team_code = Column(String(20), nullable=False)  # AUS
    away_team_logo = Column(String(255), nullable=True)
    start_at = Column(DateTime, nullable=False)
    registration_closes_at = Column(DateTime, nullable=False)
    is_lineup_announced = Column(Boolean, default=False)
    status = Column(String(20), default="UPCOMING", nullable=False)  # UPCOMING, LIVE_SCORE, INREVIEW, COMPLETED
    created_at = Column(DateTime, default=datetime.utcnow)

    contests = relationship("FantasyContest", back_populates="match", cascade="all, delete-orphan")


class FantasyContest(Base):
    __tablename__ = "fantasy_contests"

    contest_id = Column(String(64), primary_key=True)
    match_id = Column(String(64), ForeignKey("fantasy_matches.match_id", ondelete="CASCADE"), nullable=False, index=True)
    entry_fee = Column(Numeric(10, 2), default=5.00, nullable=False)
    current_prize_pool = Column(Numeric(15, 2), nullable=False)
    max_prize_pool = Column(Numeric(15, 2), nullable=False)
    first_prize = Column(Numeric(15, 2), nullable=False)
    current_capacity = Column(Integer, nullable=False)
    filled_spots = Column(Integer, default=0, nullable=False)
    max_spots = Column(Integer, nullable=False)
    capacity_milestones = Column(String(100), default="5000,10000,20000,50000")
    created_at = Column(DateTime, default=datetime.utcnow)

    match = relationship("FantasyMatch", back_populates="contests")
    entries = relationship("FantasyEntry", back_populates="contest", cascade="all, delete-orphan")


class FantasyEntry(Base):
    __tablename__ = "fantasy_entries"

    id = Column(Integer, primary_key=True, autoincrement=True)
    contest_id = Column(String(64), ForeignKey("fantasy_contests.contest_id", ondelete="CASCADE"), nullable=False, index=True)
    user_id = Column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    lineup_payload = Column(Text, nullable=True)  # JSON lineup of players, captain, vc
    total_fantasy_points = Column(Numeric(8, 2), default=0.00)
    final_rank = Column(Integer, nullable=True)
    winnings_amount = Column(Numeric(15, 2), default=0.00)
    created_at = Column(DateTime, default=datetime.utcnow)

    contest = relationship("FantasyContest", back_populates="entries")
    user = relationship("User", back_populates="fantasy_entries")

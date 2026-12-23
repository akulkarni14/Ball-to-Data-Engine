from datetime import datetime, timezone
from sqlalchemy import DateTime, ForeignKey, Index, Integer, String, JSON, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.db import Base


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


class Match(Base):
    __tablename__ = "matches"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    home_team: Mapped[str] = mapped_column(String(100))
    away_team: Mapped[str] = mapped_column(String(100))
    status: Mapped[str] = mapped_column(String(30), default="scheduled")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    innings: Mapped[list["Innings"]] = relationship(back_populates="match", cascade="all, delete-orphan")


class Innings(Base):
    __tablename__ = "innings"
    id: Mapped[int] = mapped_column(primary_key=True)
    match_id: Mapped[str] = mapped_column(ForeignKey("matches.id", ondelete="CASCADE"), index=True)
    number: Mapped[int] = mapped_column(Integer)
    next_sequence: Mapped[int] = mapped_column(Integer, default=1)
    match: Mapped[Match] = relationship(back_populates="innings")
    events: Mapped[list["DeliveryEvent"]] = relationship(back_populates="innings", cascade="all, delete-orphan")
    score: Mapped["ScoreState"] = relationship(back_populates="innings", cascade="all, delete-orphan", uselist=False)
    __table_args__ = (UniqueConstraint("match_id", "number", name="uq_innings_match_number"),)


class DeliveryEvent(Base):
    __tablename__ = "delivery_events"
    id: Mapped[str] = mapped_column(String(100), primary_key=True)
    match_id: Mapped[str] = mapped_column(ForeignKey("matches.id", ondelete="CASCADE"), index=True)
    innings_id: Mapped[int] = mapped_column(ForeignKey("innings.id", ondelete="CASCADE"))
    sequence: Mapped[int] = mapped_column(Integer)
    over: Mapped[int] = mapped_column(Integer)
    delivery: Mapped[int] = mapped_column(Integer)
    striker: Mapped[str] = mapped_column(String(100))
    non_striker: Mapped[str] = mapped_column(String(100))
    bowler: Mapped[str] = mapped_column(String(100))
    batter_runs: Mapped[int] = mapped_column(Integer, default=0)
    extra_type: Mapped[str | None] = mapped_column(String(20), nullable=True)
    extra_runs: Mapped[int] = mapped_column(Integer, default=0)
    wicket: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    accepted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    innings: Mapped[Innings] = relationship(back_populates="events")
    __table_args__ = (UniqueConstraint("innings_id", "sequence", name="uq_event_sequence"), Index("ix_events_match_sequence", "match_id", "sequence"))


class ScoreState(Base):
    __tablename__ = "score_states"
    innings_id: Mapped[int] = mapped_column(ForeignKey("innings.id", ondelete="CASCADE"), primary_key=True)
    runs: Mapped[int] = mapped_column(Integer, default=0)
    wickets: Mapped[int] = mapped_column(Integer, default=0)
    legal_deliveries: Mapped[int] = mapped_column(Integer, default=0)
    batter_stats: Mapped[dict] = mapped_column(JSON, default=dict)
    bowler_stats: Mapped[dict] = mapped_column(JSON, default=dict)
    innings: Mapped[Innings] = relationship(back_populates="score")

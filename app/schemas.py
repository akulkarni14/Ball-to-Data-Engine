from datetime import datetime
from pydantic import BaseModel, ConfigDict, Field, field_validator


class MatchCreate(BaseModel):
    home_team: str = Field(min_length=1, max_length=100)
    away_team: str = Field(min_length=1, max_length=100)


class MatchOut(MatchCreate):
    id: str
    status: str
    created_at: datetime
    model_config = ConfigDict(from_attributes=True)


class Wicket(BaseModel):
    player: str = Field(min_length=1)
    kind: str = "bowled"


class DeliveryIn(BaseModel):
    event_id: str = Field(min_length=1, max_length=100)
    innings: int = Field(ge=1)
    sequence: int = Field(ge=1)
    over: int = Field(ge=0)
    delivery: int = Field(ge=1, le=10)
    striker: str = Field(min_length=1, max_length=100)
    non_striker: str = Field(min_length=1, max_length=100)
    bowler: str = Field(min_length=1, max_length=100)
    batter_runs: int = Field(ge=0, le=6)
    extra_type: str | None = None
    extra_runs: int = Field(default=0, ge=0, le=6)
    wicket: Wicket | None = None
    created_at: datetime

    @field_validator("extra_type")
    @classmethod
    def valid_extra(cls, value):
        if value is not None and value not in {"wide", "no_ball", "bye", "leg_bye"}:
            raise ValueError("extra_type must be wide, no_ball, bye, or leg_bye")
        return value


class DeliveryOut(DeliveryIn):
    match_id: str
    accepted_at: datetime
    model_config = ConfigDict(from_attributes=True, populate_by_name=True)


class BatchDeliveryIn(BaseModel):
    events: list[DeliveryIn] = Field(min_length=1, max_length=500)


class ScoreOut(BaseModel):
    match_id: str
    innings: int
    runs: int
    wickets: int
    legal_deliveries: int
    overs: str
    batter_stats: dict
    bowler_stats: dict
    last_sequence: int
    next_sequence: int
    integrity: str = "healthy"


class HealthOut(BaseModel):
    application: str
    match_data: str
    expected_sequence: int
    stored_events: int
    gaps: list[int]

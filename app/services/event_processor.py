from dataclasses import dataclass
from copy import deepcopy
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from app.models import DeliveryEvent, Innings, Match, ScoreState
from app.schemas import DeliveryIn
from app.services.scoring import Score, apply_delivery


@dataclass
class ProcessResult:
    event: DeliveryEvent
    duplicate: bool = False


class SequenceGap(Exception):
    def __init__(self, expected: int, received: int):
        self.expected, self.received = expected, received
        super().__init__(f"sequence gap: expected {expected}, received {received}")


class EventProcessor:
    def __init__(self, session: Session):
        self.session = session

    def process(self, match: Match, payload: DeliveryIn) -> ProcessResult:
        # Serialize even the first delivery, before an innings row exists.
        self.session.execute(select(Match.id).where(Match.id == match.id).with_for_update())
        existing = self.session.get(DeliveryEvent, payload.event_id)
        if existing:
            fields = ('sequence', 'over', 'delivery', 'striker', 'non_striker', 'bowler', 'batter_runs', 'extra_type', 'extra_runs')
            if (existing.match_id != match.id or existing.innings.number != payload.innings
                    or any(getattr(existing, field) != getattr(payload, field) for field in fields)
                    or existing.wicket != (payload.wicket.model_dump() if payload.wicket else None)):
                raise ValueError('event ID already belongs to a different delivery')
            return ProcessResult(existing, duplicate=True)
        innings = self.session.scalar(select(Innings).where(Innings.match_id == match.id, Innings.number == payload.innings).with_for_update())
        if not innings:
            innings = Innings(match_id=match.id, number=payload.innings, next_sequence=1, score=ScoreState())
            self.session.add(innings)
            self.session.flush()
        if payload.sequence > innings.next_sequence:
            raise SequenceGap(innings.next_sequence, payload.sequence)
        if payload.sequence < innings.next_sequence:
            raise ValueError(f"sequence {payload.sequence} is already processed or invalid")
        event = DeliveryEvent(id=payload.event_id, match_id=match.id, innings_id=innings.id, sequence=payload.sequence,
                              over=payload.over, delivery=payload.delivery, striker=payload.striker,
                              non_striker=payload.non_striker, bowler=payload.bowler, batter_runs=payload.batter_runs,
                              extra_type=payload.extra_type, extra_runs=payload.extra_runs,
                              wicket=payload.wicket.model_dump() if payload.wicket else None, created_at=payload.created_at)
        state = innings.score or ScoreState(innings_id=innings.id)
        score = Score(state.runs, state.wickets, state.legal_deliveries, deepcopy(state.batter_stats or {}), deepcopy(state.bowler_stats or {}))
        apply_delivery(score, event)
        state.runs, state.wickets, state.legal_deliveries = score.runs, score.wickets, score.legal_deliveries
        state.batter_stats, state.bowler_stats = score.batter_stats, score.bowler_stats
        innings.next_sequence += 1
        self.session.add_all([event, state])
        try:
            self.session.flush()
        except IntegrityError:
            # The caller must roll back the entire batch, never silently discard
            # earlier deliveries and report partial success.
            raise ValueError('concurrent delivery conflict; retry the transaction')
        return ProcessResult(event)

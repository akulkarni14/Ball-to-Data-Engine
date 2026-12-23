from sqlalchemy import select
from sqlalchemy.orm import Session
from app.models import DeliveryEvent, Innings, ScoreState
from app.services.scoring import Score, apply_delivery


def replay_innings(session: Session, innings: Innings) -> Score:
    score = Score()
    events = session.scalars(select(DeliveryEvent).where(DeliveryEvent.innings_id == innings.id).order_by(DeliveryEvent.sequence)).all()
    for expected, event in enumerate(events, 1):
        if event.sequence != expected:
            raise ValueError(f'accepted history has a gap at sequence {expected}')
        apply_delivery(score, event)
    return score


def reconcile_innings(session: Session, innings: Innings) -> tuple[bool, Score]:
    replayed = replay_innings(session, innings)
    state = innings.score
    count = len(session.scalars(select(DeliveryEvent.sequence).where(DeliveryEvent.innings_id == innings.id)).all())
    consistent = projection_matches(innings, replayed) and innings.next_sequence == count + 1
    if not consistent:
        if not state:
            state = ScoreState(innings_id=innings.id)
            innings.score = state
            session.add(state)
        state.runs, state.wickets, state.legal_deliveries = replayed.runs, replayed.wickets, replayed.legal_deliveries
        state.batter_stats, state.bowler_stats = replayed.batter_stats, replayed.bowler_stats
        innings.next_sequence = count + 1
    return bool(consistent), replayed


def projection_matches(innings: Innings, replayed: Score) -> bool:
    state = innings.score
    return state is not None and all(getattr(state, key) == getattr(replayed, key)
        for key in ('runs', 'wickets', 'legal_deliveries', 'batter_stats', 'bowler_stats'))

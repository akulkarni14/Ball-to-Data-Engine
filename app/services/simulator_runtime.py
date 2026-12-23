import asyncio
import logging
from app.db import SessionLocal
from app.models import Match, Innings
from app.services.event_processor import EventProcessor, SequenceGap
from app.services.simulator import sample_events
from app.websocket import manager
from app.schemas import ScoreOut

log = logging.getLogger("livecricket.simulator.runtime")


def score_payload_for_runtime(match_id, innings):
    state = innings.score
    return ScoreOut(match_id=match_id, innings=innings.number, runs=state.runs, wickets=state.wickets,
        legal_deliveries=state.legal_deliveries, overs=f"{state.legal_deliveries // 6}.{state.legal_deliveries % 6}",
        batter_stats=state.batter_stats or {}, bowler_stats=state.bowler_stats or {},
        last_sequence=max(0, innings.next_sequence - 1), next_sequence=innings.next_sequence)


class Simulation:
    def __init__(self, match_id: str, interval: float, duplicate_at: int | None, out_of_order: bool):
        self.match_id, self.interval = match_id, interval
        self.duplicate_at, self.out_of_order = duplicate_at, out_of_order
        self.paused = asyncio.Event(); self.paused.set()
        self.task: asyncio.Task | None = None
        self.status = "created"

    async def run(self):
        events = list(sample_events())
        if self.out_of_order:
            events[1], events[2] = events[2], events[1]
            log.warning("simulation injected out-of-order events for %s", self.match_id)
        self.status = "running"
        for index, payload in enumerate(events, 1):
            await self.paused.wait()
            with SessionLocal() as session:
                match = session.get(Match, self.match_id)
                if not match: self.status = "failed"; return
                try:
                    result = EventProcessor(session).process(match, payload); session.commit()
                    if not result.duplicate:
                        innings = session.get(Innings, result.event.innings_id)
                        await manager.publish(self.match_id, score_payload_for_runtime(self.match_id, innings).model_dump(mode="json"))
                except SequenceGap:
                    session.rollback(); log.warning("simulation observed sequence gap at event %s", payload.event_id)
                if self.duplicate_at == index:
                    log.warning("simulation injected duplicate at event %s", payload.event_id)
                    with SessionLocal() as retry_session:
                        EventProcessor(retry_session).process(retry_session.get(Match, self.match_id), payload)
                        retry_session.commit()
            await asyncio.sleep(self.interval)
        self.status = "completed"

    def start(self):
        if not self.task or self.task.done(): self.task = asyncio.create_task(self.run())
        return self

    def pause(self): self.paused.clear(); self.status = "paused"
    def resume(self): self.paused.set(); self.status = "running"


simulations: dict[str, Simulation] = {}

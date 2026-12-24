import logging
from contextlib import asynccontextmanager
from uuid import uuid4
from fastapi import Depends, FastAPI, Header, HTTPException, Query, WebSocket, WebSocketDisconnect
from fastapi.staticfiles import StaticFiles
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.config import get_settings
from app.db import Base, engine, get_db
from app.models import DeliveryEvent, Innings, Match
from app.schemas import BatchDeliveryIn, DeliveryIn, DeliveryOut, HealthOut, MatchCreate, MatchOut, ScoreOut
from app.services.event_processor import EventProcessor, SequenceGap
from app.services.replay import reconcile_innings, replay_innings, projection_matches
from app.services.simulator_runtime import Simulation, simulations
from app.websocket import manager

logging.basicConfig(level=get_settings().log_level, format="%(asctime)s %(levelname)s %(message)s")


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(engine)
    yield


app = FastAPI(title="Ball to Data Engine", version="0.1.0", lifespan=lifespan)
app.mount("/dashboard", StaticFiles(directory="frontend", html=True), name="dashboard")


def find_match(session: Session, match_id: str) -> Match:
    match = session.get(Match, match_id)
    if not match:
        raise HTTPException(404, "match not found")
    return match


def score_payload(match_id: str, innings: Innings, integrity="healthy"):
    state = innings.score
    last = max(0, innings.next_sequence - 1)
    return ScoreOut(match_id=match_id, innings=innings.number, runs=state.runs, wickets=state.wickets,
                    legal_deliveries=state.legal_deliveries, overs=f"{state.legal_deliveries // 6}.{state.legal_deliveries % 6}",
                    batter_stats=state.batter_stats or {}, bowler_stats=state.bowler_stats or {}, last_sequence=last,
                    next_sequence=innings.next_sequence, integrity=integrity)


@app.get("/health")
def app_health():
    return {"status": "ok"}


@app.post("/api/v1/matches", response_model=MatchOut, status_code=201)
def create_match(payload: MatchCreate, session: Session = Depends(get_db)):
    match = Match(id=str(uuid4()), home_team=payload.home_team, away_team=payload.away_team, status="live")
    session.add(match); session.commit(); session.refresh(match)
    return match


@app.get("/api/v1/matches", response_model=list[MatchOut])
def list_matches(session: Session = Depends(get_db)):
    return session.scalars(select(Match).order_by(Match.created_at.desc())).all()


@app.get("/api/v1/matches/{match_id}", response_model=MatchOut)
def get_match(match_id: str, session: Session = Depends(get_db)):
    return find_match(session, match_id)


@app.post("/api/v1/matches/{match_id}/events", response_model=DeliveryOut)
async def ingest(match_id: str, payload: DeliveryIn, session: Session = Depends(get_db)):
    match = find_match(session, match_id)
    try:
        result = EventProcessor(session).process(match, payload)
        session.commit()
    except SequenceGap as exc:
        session.rollback()
        raise HTTPException(409, {"code": "sequence_gap", "expected": exc.expected, "received": exc.received})
    except ValueError as exc:
        session.rollback(); raise HTTPException(409, str(exc))
    event = result.event
    if not result.duplicate:
        innings = session.get(Innings, event.innings_id)
        await manager.publish(match_id, score_payload(match_id, innings).model_dump(mode="json"))
    return DeliveryOut(event_id=event.id, innings=event.innings.number, sequence=event.sequence, over=event.over, delivery=event.delivery,
                       striker=event.striker, non_striker=event.non_striker, bowler=event.bowler, batter_runs=event.batter_runs,
                       extra_type=event.extra_type, extra_runs=event.extra_runs, wicket=event.wicket, created_at=event.created_at,
                       match_id=event.match_id, accepted_at=event.accepted_at)


@app.post("/api/v1/matches/{match_id}/events/batch", response_model=list[DeliveryOut])
async def ingest_batch(match_id: str, payload: BatchDeliveryIn, session: Session = Depends(get_db)):
    match = find_match(session, match_id)
    results = []
    try:
        for item in payload.events:
            result = EventProcessor(session).process(match, item)
            results.append(result)
        session.commit()
    except SequenceGap as exc:
        session.rollback()
        raise HTTPException(409, {"code": "sequence_gap", "expected": exc.expected, "received": exc.received})
    except ValueError as exc:
        session.rollback(); raise HTTPException(409, str(exc))
    output = []
    for result in results:
        event = result.event
        output.append(DeliveryOut(event_id=event.id, innings=event.innings.number, sequence=event.sequence, over=event.over,
            delivery=event.delivery, striker=event.striker, non_striker=event.non_striker, bowler=event.bowler,
            batter_runs=event.batter_runs, extra_type=event.extra_type, extra_runs=event.extra_runs, wicket=event.wicket,
            created_at=event.created_at, match_id=event.match_id, accepted_at=event.accepted_at))
    for result in results:
        if not result.duplicate:
            innings = session.get(Innings, result.event.innings_id)
            await manager.publish(match_id, score_payload(match_id, innings).model_dump(mode="json"))
    return output


@app.post("/api/v1/matches/{match_id}/simulation/start")
async def simulation_start(match_id: str, interval: float = Query(1.0, ge=0.05, le=60), duplicate_at: int | None = Query(None, ge=1), out_of_order: bool = False, session: Session = Depends(get_db)):
    find_match(session, match_id)
    simulation = Simulation(match_id, interval, duplicate_at, out_of_order).start()
    simulations[match_id] = simulation
    return {"match_id": match_id, "status": simulation.status}


@app.post("/api/v1/matches/{match_id}/simulation/pause")
def simulation_pause(match_id: str):
    simulation = simulations.get(match_id)
    if not simulation: raise HTTPException(404, "simulation not found")
    simulation.pause(); return {"match_id": match_id, "status": simulation.status}


@app.post("/api/v1/matches/{match_id}/simulation/resume")
def simulation_resume(match_id: str):
    simulation = simulations.get(match_id)
    if not simulation: raise HTTPException(404, "simulation not found")
    simulation.resume(); return {"match_id": match_id, "status": simulation.status}


@app.get("/api/v1/matches/{match_id}/events", response_model=list[DeliveryOut])
def events(match_id: str, offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=500), session: Session = Depends(get_db)):
    find_match(session, match_id)
    rows = session.scalars(select(DeliveryEvent).join(Innings).where(DeliveryEvent.match_id == match_id).order_by(Innings.number, DeliveryEvent.sequence).offset(offset).limit(limit)).all()
    return [DeliveryOut(event_id=e.id, innings=e.innings.number, match_id=e.match_id,
        accepted_at=e.accepted_at, **{field: getattr(e, field) for field in
        ('sequence', 'over', 'delivery', 'striker', 'non_striker', 'bowler', 'batter_runs', 'extra_type', 'extra_runs', 'wicket', 'created_at')}) for e in rows]


@app.get("/api/v1/matches/{match_id}/scorecard", response_model=list[ScoreOut])
def scorecard(match_id: str, session: Session = Depends(get_db)):
    find_match(session, match_id)
    innings = session.scalars(select(Innings).where(Innings.match_id == match_id).order_by(Innings.number)).all()
    return [score_payload(match_id, i) for i in innings]


@app.get("/api/v1/matches/{match_id}/health", response_model=HealthOut)
def match_health(match_id: str, session: Session = Depends(get_db)):
    find_match(session, match_id)
    innings = session.scalars(select(Innings).where(Innings.match_id == match_id)).all()
    gaps, count, expected = [], 0, 1
    consistent = True
    for i in innings:
        sequences = session.scalars(select(DeliveryEvent.sequence).where(DeliveryEvent.innings_id == i.id).order_by(DeliveryEvent.sequence)).all()
        count += len(sequences); expected = i.next_sequence
        gaps.extend([n for n in range(1, expected) if n not in sequences])
        try:
            consistent = consistent and projection_matches(i, replay_innings(session, i)) and i.next_sequence == len(sequences) + 1
        except ValueError:
            consistent = False
    return HealthOut(application="healthy", match_data="healthy" if consistent and not gaps else "degraded", expected_sequence=expected, stored_events=count, gaps=gaps)


@app.post("/api/v1/matches/{match_id}/reconcile", response_model=list[ScoreOut])
def reconcile(match_id: str, x_admin_token: str | None = Header(None), session: Session = Depends(get_db)):
    if x_admin_token != get_settings().admin_token:
        raise HTTPException(403, "admin token required")
    find_match(session, match_id)
    session.execute(select(Match.id).where(Match.id == match_id).with_for_update())
    innings = session.scalars(select(Innings).where(Innings.match_id == match_id)).all()
    result = []
    for i in innings:
        try:
            consistent, _ = reconcile_innings(session, i)
        except ValueError as exc:
            session.rollback()
            raise HTTPException(409, str(exc)) from exc
        result.append(score_payload(match_id, i, "healthy" if consistent else "repaired"))
    session.commit()
    return result


@app.websocket("/ws/matches/{match_id}")
async def match_socket(websocket: WebSocket, match_id: str):
    await manager.connect(match_id, websocket)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        manager.disconnect(match_id, websocket)

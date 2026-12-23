from datetime import datetime, timezone
import pytest
from fastapi.testclient import TestClient
from app.db import Base, get_db
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from app.main import app


@pytest.fixture(autouse=True)
def database(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path / 'test.db'}", connect_args={'check_same_thread': False})
    monkeypatch.setattr('app.main.engine', engine)
    def isolated_db():
        with Session(engine) as session:
            yield session
    app.dependency_overrides[get_db] = isolated_db
    Base.metadata.create_all(engine)
    yield
    app.dependency_overrides.clear()
    engine.dispose()


def payload(event_id="e1", sequence=1):
    return {"event_id": event_id, "innings": 1, "sequence": sequence, "over": 0, "delivery": sequence,
            "striker": "A", "non_striker": "B", "bowler": "C", "batter_runs": 1,
            "created_at": datetime.now(timezone.utc).isoformat()}


def test_duplicate_is_idempotent():
    with TestClient(app) as client:
        match = client.post("/api/v1/matches", json={"home_team": "A", "away_team": "B"}).json()
        url = f"/api/v1/matches/{match['id']}/events"
        assert client.post(url, json=payload()).status_code == 200
        assert client.post(url, json=payload()).status_code == 200
        assert client.get(f"/api/v1/matches/{match['id']}/scorecard").json()[0]["runs"] == 1


def test_gap_is_explicit():
    with TestClient(app) as client:
        match = client.post("/api/v1/matches", json={"home_team": "A", "away_team": "B"}).json()
        response = client.post(f"/api/v1/matches/{match['id']}/events", json=payload(sequence=2))
        assert response.status_code == 409 and response.json()["detail"]["code"] == "sequence_gap"


def test_admin_reconcile_requires_token():
    with TestClient(app) as client:
        match = client.post("/api/v1/matches", json={"home_team": "A", "away_team": "B"}).json()
        assert client.post(f"/api/v1/matches/{match['id']}/reconcile").status_code == 403


def test_history_and_player_statistics_survive_new_sessions():
    with TestClient(app) as client:
        match = client.post('/api/v1/matches', json={'home_team': 'A', 'away_team': 'B'}).json()
        base = f"/api/v1/matches/{match['id']}"
        for sequence in (1, 2):
            assert client.post(base + '/events', json=payload(f'e{sequence}', sequence)).status_code == 200
        history = client.get(base + '/events')
        assert history.status_code == 200
        assert [e['event_id'] for e in history.json()] == ['e1', 'e2']
        score = client.get(base + '/scorecard').json()[0]
        assert score['batter_stats']['A'] == {'runs': 2, 'balls': 2}
        assert score['bowler_stats']['C'] == {'runs': 2, 'balls': 2, 'wickets': 0}


def test_event_id_cannot_be_reused_for_different_data_or_match():
    with TestClient(app) as client:
        matches = [client.post('/api/v1/matches', json={'home_team': 'A', 'away_team': 'B'}).json()['id'] for _ in range(2)]
        url = f'/api/v1/matches/{matches[0]}/events'
        original = payload()
        assert client.post(url, json=original).status_code == 200
        assert client.post(url, json={**original, 'batter_runs': 4}).status_code == 409
        assert client.post(f'/api/v1/matches/{matches[1]}/events', json=original).status_code == 409


def test_batch_gap_rolls_back_all_deliveries():
    with TestClient(app) as client:
        match = client.post('/api/v1/matches', json={'home_team': 'A', 'away_team': 'B'}).json()
        base = f"/api/v1/matches/{match['id']}"
        response = client.post(base + '/events/batch', json={'events': [payload(), payload('e3', 3)]})
        assert response.status_code == 409
        assert client.get(base + '/events').json() == []
        assert client.get(base + '/scorecard').json() == []


def test_integrity_detects_and_repairs_statistics_and_counter():
    from sqlalchemy import select
    from app.models import Innings
    from app.config import get_settings
    with TestClient(app) as client:
        match = client.post('/api/v1/matches', json={'home_team': 'A', 'away_team': 'B'}).json()
        base = f"/api/v1/matches/{match['id']}"
        assert client.post(base + '/events', json=payload()).status_code == 200
        dependency = app.dependency_overrides[get_db]()
        session = next(dependency)
        innings = session.scalar(select(Innings))
        innings.score.batter_stats = {'A': {'runs': 99, 'balls': 99}}
        innings.next_sequence = 1
        session.commit()
        dependency.close()
        assert client.get(base + '/health').json()['match_data'] == 'degraded'
        response = client.post(base + '/reconcile', headers={'X-Admin-Token': get_settings().admin_token})
        assert response.status_code == 200
        assert response.json()[0]['batter_stats']['A']['runs'] == 1
        assert response.json()[0]['next_sequence'] == 2
        assert client.get(base + '/health').json()['match_data'] == 'healthy'

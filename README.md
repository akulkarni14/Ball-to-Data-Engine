# LiveCricket

LiveCricket is a small, fault-tolerant real-time cricket pipeline. It validates ball-by-ball events, applies cricket scoring rules, persists accepted history and a score projection in one transaction, and publishes committed scores to WebSocket clients.

## Run locally

```bash
python -m venv .venv
.venv\\Scripts\\activate
pip install -e ".[test,load]"
uvicorn app.main:app --reload
```

The default database is SQLite. Copy `.env.example` to `.env` to configure it. Docker runs the API with PostgreSQL:

```bash
docker compose up --build
```

For managed schema changes, run `alembic upgrade head` before starting the API. The startup `create_all()` fallback is retained for the zero-setup SQLite demo.

Open `/docs` for the interactive API. Create a match, then post events in sequence. A duplicate event ID is idempotent. A future sequence returns `409 sequence_gap` and must be retried after the missing event. Reconciliation requires `X-Admin-Token`.

The dashboard is in `frontend/`; serve it from the API host or copy its files into a static host. WebSocket clients connect to `/ws/matches/{match_id}` and receive authoritative scores only after commit.

## Architecture

```mermaid
flowchart LR
  Client --> API[FastAPI ingestion]
  API --> TX[(PostgreSQL / SQLite transaction)]
  TX --> History[Accepted event history]
  TX --> Projection[Score projection]
  API --> WS[In-process WebSocket dispatcher]
  History --> Replay[Replay / reconciliation]
  Simulator --> API
```

## Tests and load test

```bash
pytest
locust -f scripts/load_test.py --host http://localhost:8000
```

The load script is reproducible, but no benchmark numbers are claimed until it is run on a specified machine and workload. Locust reports p50/p95/p99 latency and error rate.

## Design notes

- Unique event IDs plus a database uniqueness constraint prevent double counting. The per-innings sequence constraint protects concurrent submissions.
- Gaps are rejected explicitly; events are not silently dropped. Clients retry missing sequences, and accepted history can be replayed.
- Event insertion, projection update, and next-sequence advancement share one transaction. WebSocket publication occurs only after commit.
- Reconciliation replays accepted events in sequence order and repairs a mismatched projection. This is the restart recovery path because history is authoritative.
- The MVP supports common runs, wides, no-balls, byes, leg-byes, wickets, and basic batter/bowler statistics. It does not model every cricket law, such as striker rotation or dismissal-specific legality.

## Sample workflow

```bash
curl -X POST http://localhost:8000/api/v1/matches -H "Content-Type: application/json" -d '{"home_team":"North","away_team":"South"}'
curl http://localhost:8000/api/v1/matches/{match_id}/scorecard
```

The simulator fixture and duplicate/out-of-order failure injection helpers are in `app/services/simulator.py`. See [docs/design.md](docs/design.md) for the ingestion and crash-recovery diagrams.

Simulator controls are available at `POST /api/v1/matches/{id}/simulation/start?interval=1&duplicate_at=2&out_of_order=true`, plus `/pause` and `/resume`. Batch ingestion is available at `POST /api/v1/matches/{id}/events/batch` with `{ "events": [...] }`.

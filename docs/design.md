# Engineering design

## Ingestion and consistency

```mermaid
sequenceDiagram
  participant C as Client
  participant A as API
  participant D as Database
  participant W as WebSocket clients
  C->>A: POST delivery event
  A->>D: check event ID and sequence
  D-->>A: duplicate, gap, or accepted
  A->>D: insert history + update projection
  A->>D: commit
  A->>W: publish authoritative score
```

Unique event IDs make retries safe. Future sequence numbers return the expected number, preserving an explicit retry workflow. History and projection are committed atomically. Broadcast happens after commit, so clients never receive a success that the database rejected.

## Crash recovery

```mermaid
flowchart TD
  Crash[Process restarts] --> Read[Read accepted events]
  Read --> Replay[Replay in sequence order]
  Replay --> Compare{Projection matches?}
  Compare -->|yes| Serve[Serve score]
  Compare -->|no| Repair[Admin reconcile repairs projection]
  Repair --> Serve
```

## Scaling trade-offs

The in-process WebSocket manager is appropriate for one local instance. Multiple instances need shared connection fan-out, a transactional outbox, broker delivery, and consumer idempotency. PostgreSQL remains the correctness boundary.

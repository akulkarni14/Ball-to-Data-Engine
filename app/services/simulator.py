import asyncio
import logging
from datetime import datetime, timezone
from app.schemas import DeliveryIn

log = logging.getLogger("livecricket.simulator")
SAMPLE = [(0, 1, 0, None, 0), (0, 2, 1, None, 0), (0, 3, 4, None, 0), (0, 4, 0, "wide", 1), (0, 5, 2, None, 0), (0, 6, 6, None, 0)]


def sample_events():
    for sequence, (over, delivery, runs, extra, extra_runs) in enumerate(SAMPLE, 1):
        yield DeliveryIn(event_id=f"sample-{sequence}", innings=1, sequence=sequence, over=over, delivery=delivery,
            striker="A. Batter", non_striker="B. Batter", bowler="C. Bowler", batter_runs=runs,
            extra_type=extra, extra_runs=extra_runs, created_at=datetime.now(timezone.utc))


async def replay(send, interval=1.0, duplicate_at=None, out_of_order=False):
    events = list(sample_events())
    if out_of_order and len(events) > 2:
        events[1], events[2] = events[2], events[1]
        log.warning("injected out-of-order events")
    for index, event in enumerate(events):
        await send(event)
        if duplicate_at == index + 1:
            log.warning("injected duplicate event %s", event.event_id)
            await send(event)
        await asyncio.sleep(interval)

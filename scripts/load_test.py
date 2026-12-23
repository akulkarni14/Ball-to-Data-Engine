from locust import HttpUser, between, task
from datetime import datetime, timezone
import uuid


class LiveCricketUser(HttpUser):
    wait_time = between(0.1, 0.5)
    def on_start(self):
        response = self.client.post("/api/v1/matches", json={"home_team": "Load A", "away_team": "Load B"})
        self.match_id, self.sequence = response.json()["id"], 0

    @task(4)
    def ingest(self):
        self.sequence += 1
        self.client.post(f"/api/v1/matches/{self.match_id}/events", json={"event_id": str(uuid.uuid4()), "innings": 1,
            "sequence": self.sequence, "over": (self.sequence - 1)//6, "delivery": (self.sequence - 1)%6 + 1,
            "striker": "A", "non_striker": "B", "bowler": "C", "batter_runs": 1,
            "created_at": datetime.now(timezone.utc).isoformat()})

    @task
    def scorecard(self):
        self.client.get(f"/api/v1/matches/{self.match_id}/scorecard")

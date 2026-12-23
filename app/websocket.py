from collections import defaultdict
from fastapi import WebSocket


class ConnectionManager:
    def __init__(self):
        self.connections = defaultdict(set)

    async def connect(self, match_id: str, websocket: WebSocket):
        await websocket.accept()
        self.connections[match_id].add(websocket)

    def disconnect(self, match_id: str, websocket: WebSocket):
        self.connections[match_id].discard(websocket)

    async def publish(self, match_id: str, payload: dict):
        stale = []
        for connection in list(self.connections[match_id]):
            try:
                await connection.send_json(payload)
            except Exception:
                stale.append(connection)
        for connection in stale:
            self.disconnect(match_id, connection)


manager = ConnectionManager()

"""
api/websocket.py — WebSocket endpoint.
Pushes live robot states to the dashboard at 10 Hz.
Populated by WebotsAdapter (live Webots telemetry).
"""

import asyncio
import time
from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from brain import world

router = APIRouter()

# Latest raw frame from Supervisor (set by WebotsAdapter)
_webots_frame: dict = {}
_last_ts: float = 0.0


def set_webots_snapshot(snap: dict):
    """Called by WebotsAdapter every Webots tick."""
    global _webots_frame, _last_ts
    _webots_frame = snap
    _last_ts = time.time()
    # Update Brain world state
    for r in snap.get("robots", []):
        world.update_robot(
            r["robot_id"], r["x"], r["y"], r["heading"],
            r["battery"], r["state"], r.get("task", ""), r.get("stuck", False)
        )
    # Sync shelves
    if snap.get("shelves"):
        world.set_shelves(snap["shelves"])


def _build_payload() -> dict:
    """Merge Brain path data with live Webots positions for the dashboard."""
    robots = []
    for r in world.all_robots():
        path = world.get_path(r.robot_id)
        robots.append({
            "robot_id": r.robot_id,
            "x": r.x, "y": r.y, "heading": r.heading,
            "battery": r.battery, "state": r.state,
            "task": r.task, "stuck": r.stuck,
            "path": [{"x": wp[0], "y": wp[1]} for wp in path],
        })

    # Get shelves + obstacles from Supervisor frame
    shelves   = _webots_frame.get("shelves", [])
    dyn_obs   = _webots_frame.get("dynamic_obstacles", [])

    # Fleet summary
    total    = len(robots)
    moving   = sum(1 for r in robots if r["state"] == "MOVING")
    idle     = sum(1 for r in robots if r["state"] == "IDLE")
    charging = sum(1 for r in robots if r["state"] == "CHARGING")
    avg_bat  = round(sum(r["battery"] for r in robots) / total, 1) if total else 0

    return {
        "ts":                time.time(),
        "webots_connected":  (time.time() - _last_ts) < 3.0,
        "robots":            robots,
        "dynamic_obstacles": dyn_obs,
        "warehouse": {
            "shelves": shelves,
            "width": 20, "height": 30,
        },
        "fleet_summary": {
            "total": total, "moving": moving,
            "idle": idle, "charging": charging,
            "avg_battery": avg_bat,
        },
        "events": world.get_events(),
    }


class _Manager:
    def __init__(self):
        self._conns: list[WebSocket] = []

    async def connect(self, ws: WebSocket):
        await ws.accept()
        self._conns.append(ws)

    def disconnect(self, ws: WebSocket):
        if ws in self._conns:
            self._conns.remove(ws)

    async def broadcast(self, data: dict):
        dead = []
        for c in list(self._conns):
            try:
                await c.send_json(data)
            except Exception:
                dead.append(c)
        for c in dead:
            self.disconnect(c)


_manager = _Manager()


@router.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    await _manager.connect(websocket)
    try:
        while True:
            payload = _build_payload()
            try:
                await websocket.send_json(payload)
            except Exception:
                break
            await asyncio.sleep(0.1)   # 10 Hz
    except WebSocketDisconnect:
        pass
    finally:
        _manager.disconnect(websocket)

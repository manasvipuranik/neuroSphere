"""
api/routes.py — REST endpoints.
"""

from fastapi import APIRouter
from pydantic import BaseModel
from typing import Optional

from brain import brain, world
from communication.command_bus import bus

router = APIRouter()


class MoveRequest(BaseModel):
    x: float
    y: float
    label: str = "Custom"


class MissionRequest(BaseModel):
    pickup_x: float
    pickup_y: float
    drop_x: float
    drop_y: float
    priority: str = "MEDIUM"


def _send(cmd: dict):
    bus.publish(cmd["robot"], cmd["command"], cmd.get("payload", {}))


def _best_idle_robot() -> str | None:
    """Pick the robot with highest battery that is IDLE."""
    idle = [r for r in world.all_robots() if r.state == "IDLE"]
    if not idle:
        # Fall back to any robot
        idle = world.all_robots()
    if not idle:
        return None
    return max(idle, key=lambda r: r.battery).robot_id


@router.get("/health")
def health():
    return {"status": "ok", "version": "5.0.0"}


@router.get("/fleet")
def fleet():
    robots = world.all_robots()
    return {
        "robots": [
            {
                "robot_id": r.robot_id,
                "x": r.x, "y": r.y, "heading": r.heading,
                "battery": r.battery, "state": r.state,
                "task": r.task, "stuck": r.stuck,
                "path": [{"x": wp[0], "y": wp[1]} for wp in world.get_path(r.robot_id)],
            }
            for r in robots
        ]
    }


@router.post("/robot/{robot_id}/move")
def robot_move(robot_id: str, x: Optional[float] = None, y: Optional[float] = None,
               label: str = "Custom", req: Optional[MoveRequest] = None):
    """
    Move robot to (x, y).
    Accepts EITHER query params (?x=1&y=2) OR JSON body {"x":1,"y":2}.
    Dashboard uses query params for map-click; both are supported.
    """
    # Resolve coords from whichever format was sent
    gx = (req.x if req else x)
    gy = (req.y if req else y)
    lbl = (req.label if req else label)

    if gx is None or gy is None:
        return {"success": False, "message": "x and y are required"}

    cmd = brain.assign_goal(robot_id, gx, gy)
    if "error" in cmd:
        return {"success": False, "message": cmd["error"]}
    cmd["payload"]["label"] = lbl
    _send(cmd)
    return {"success": True, "robot": robot_id, "waypoints": len(cmd["payload"]["path"])}


@router.post("/missions")
def create_mission(req: MissionRequest):
    """
    Dashboard 'Send' button: pick best robot, go to pickup then drop.
    Sends robot to pickup first; drop can be a second command after arrival
    (for now: go directly to pickup, dashboard shows it as a mission).
    """
    robot_id = _best_idle_robot()
    if not robot_id:
        return {"success": False, "message": "No robots available"}

    # Plan path to pickup first
    cmd = brain.assign_goal(robot_id, req.pickup_x, req.pickup_y)
    if "error" in cmd:
        return {"success": False, "message": cmd["error"]}
    cmd["payload"]["label"] = "Mission: Pickup"
    _send(cmd)

    world.add_event(f"Mission: {robot_id} → pickup({req.pickup_x:.1f},{req.pickup_y:.1f})")
    return {
        "success": True,
        "robot": robot_id,
        "message": f"{robot_id} heading to pickup",
    }


@router.post("/robot/{robot_id}/stop")
def robot_stop(robot_id: str):
    _send(brain.stop_robot(robot_id))
    return {"success": True, "robot": robot_id}


@router.post("/robot/{robot_id}/charge")
def robot_charge(robot_id: str):
    world.clear_path(robot_id)
    _send({"robot": robot_id, "command": "CHARGE", "payload": {}})
    world.add_event(f"{robot_id} sent to charge")
    return {"success": True, "robot": robot_id}


@router.post("/stop_all")
def stop_all():
    for rid in world.ROBOT_IDS:
        _send(brain.stop_robot(rid))
    world.add_event("Emergency stop — all robots halted")
    return {"success": True}


@router.post("/charge_all")
def charge_all():
    for rid in world.ROBOT_IDS:
        world.clear_path(rid)
        _send({"robot": rid, "command": "CHARGE", "payload": {}})
    world.add_event("All robots sent to charge")
    return {"success": True}


@router.get("/events")
def events():
    return {"events": world.get_events()}

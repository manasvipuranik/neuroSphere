"""
brain/world.py — Single source of truth.

Stores:
  - Robot positions / headings / goals
  - Shelf obstacle set (for path planning)

Updated by the Supervisor via telemetry.
Read by the planner and API.
"""

from brain.models import RobotInfo
from brain.utils import world_to_grid

# Known robot IDs
ROBOT_IDS = ["R01", "R02", "R03", "R04"]

# Shelf obstacles as grid cells — built once from the .wbt world file
# The Supervisor also syncs this live via telemetry
_shelf_cells: set[tuple[int, int]] = set()

# Robot state table
_robots: dict[str, RobotInfo] = {
    rid: RobotInfo(robot_id=rid) for rid in ROBOT_IDS
}

# Active paths: robot_id → list of (x, y) world waypoints
_paths: dict[str, list[tuple[float, float]]] = {rid: [] for rid in ROBOT_IDS}

# Goals: robot_id → (gx, gy) world coords or None
_goals: dict[str, tuple[float, float] | None] = {rid: None for rid in ROBOT_IDS}

# Recent event log (for dashboard)
_events: list[dict] = []


# ── Robot accessors ──────────────────────────────────────────────────────────

def get_robot(robot_id: str) -> RobotInfo | None:
    return _robots.get(robot_id)

def all_robots() -> list[RobotInfo]:
    return list(_robots.values())

def update_robot(robot_id: str, x: float, y: float, heading: float,
                 battery: float, state: str, task: str = "", stuck: bool = False):
    """Called by telemetry receiver on every Supervisor tick."""
    r = _robots.get(robot_id)
    if r is None:
        return
    r.x = x; r.y = y; r.heading = heading
    r.battery = battery; r.state = state
    r.task = task; r.stuck = stuck


# ── Path / goal accessors ────────────────────────────────────────────────────

def set_path(robot_id: str, waypoints: list[tuple[float, float]], goal: tuple[float, float]):
    _paths[robot_id] = list(waypoints)
    _goals[robot_id] = goal

def get_path(robot_id: str) -> list[tuple[float, float]]:
    return _paths.get(robot_id, [])

def get_goal(robot_id: str) -> tuple[float, float] | None:
    return _goals.get(robot_id)

def clear_path(robot_id: str):
    _paths[robot_id] = []
    _goals[robot_id] = None


# ── Obstacle map ─────────────────────────────────────────────────────────────

def set_shelves(shelf_world_coords: list[dict]):
    """Receive shelf list from Supervisor telemetry and convert to grid cells."""
    global _shelf_cells
    cells = set()
    for s in shelf_world_coords:
        cx, cy = world_to_grid(s["x"], s["y"])
        # Inflate by 1 cell for safety clearance
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                cells.add((cx + dx, cy + dy))
    _shelf_cells = cells

def get_obstacles() -> set[tuple[int, int]]:
    return _shelf_cells


# ── Event log ────────────────────────────────────────────────────────────────

def add_event(msg: str):
    _events.append({"msg": msg})
    if len(_events) > 200:
        _events.pop(0)

def get_events() -> list[dict]:
    return list(_events[-50:])

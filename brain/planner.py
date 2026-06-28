"""
brain/planner.py — Path planning only.

A* on a 1m grid, then proper line-of-sight smoothing with obstacle check.
"""

import heapq
import math
from brain.utils import world_to_grid, grid_to_world

GRID_W = 40   # covers ±20 m in X
GRID_H = 60   # covers ±30 m in Y


def _heuristic(a, b):
    return math.hypot(a[0] - b[0], a[1] - b[1])


def _astar(start, goal, blocked):
    """A* on integer grid. Returns cell list from start (exclusive) to goal (inclusive)."""
    if start == goal:
        return []

    open_set = []
    heapq.heappush(open_set, (0.0, start))
    came_from = {}
    g_score = {start: 0.0}

    while open_set:
        _, cur = heapq.heappop(open_set)
        if cur == goal:
            path = []
            while cur in came_from:
                path.append(cur)
                cur = came_from[cur]
            path.reverse()
            return path

        for dx, dy in [(1,0),(-1,0),(0,1),(0,-1),(1,1),(-1,1),(1,-1),(-1,-1)]:
            nb = (cur[0]+dx, cur[1]+dy)
            if not (-GRID_W//2 <= nb[0] < GRID_W//2 and -GRID_H//2 <= nb[1] < GRID_H//2):
                continue
            if nb in blocked:
                continue
            cost = g_score[cur] + (1.414 if dx and dy else 1.0)
            if cost < g_score.get(nb, float("inf")):
                came_from[nb] = cur
                g_score[nb] = cost
                heapq.heappush(open_set, (cost + _heuristic(nb, goal), nb))

    print(f"[Planner] WARNING: no path {start}→{goal}, falling back to direct")
    return [goal]


def _line_clear(a, b, blocked):
    """
    True if the straight line between grid cells a and b passes through no blocked cell.
    Uses Bresenham's line algorithm.
    """
    x0, y0 = a
    x1, y1 = b
    dx = abs(x1 - x0); dy = abs(y1 - y0)
    sx = 1 if x1 > x0 else -1
    sy = 1 if y1 > y0 else -1
    err = dx - dy
    x, y = x0, y0
    while True:
        if (x, y) != a and (x, y) in blocked:
            return False
        if x == x1 and y == y1:
            break
        e2 = 2 * err
        if e2 > -dy: err -= dy; x += sx
        if e2 <  dx: err += dx; y += sy
    return True


def _smooth(path, blocked):
    """
    Greedy line-of-sight smoothing with real obstacle check (Bresenham).
    Skips intermediate waypoints when the straight line is clear.
    """
    if len(path) <= 2:
        return path

    smoothed = [path[0]]
    i = 0
    while i < len(path) - 1:
        # Find the furthest point reachable in a straight line
        j = len(path) - 1
        while j > i + 1:
            if _line_clear(path[i], path[j], blocked):
                break
            j -= 1
        smoothed.append(path[j])
        i = j

    return smoothed


def plan_path(wx, wy, gx, gy, blocked):
    """
    Plan path from world (wx,wy) → (gx,gy).
    Returns list of world-coord waypoints.
    """
    start = world_to_grid(wx, wy)
    goal  = world_to_grid(gx, gy)

    print(f"[Planner] {wx:.2f},{wy:.2f} → {gx:.2f},{gy:.2f}  "
          f"grid {start}→{goal}  obstacles={len(blocked)}")

    grid_path = _astar(start, goal, blocked)

    if not grid_path:
        print("[Planner] Already at goal")
        return [(gx, gy)]

    # Smooth using actual obstacle data
    smoothed = _smooth([start] + grid_path, blocked)

    # Convert to world coords
    waypoints = [grid_to_world(*c) for c in smoothed[1:]]  # skip start cell

    # Always end at the exact requested goal (sub-grid precision)
    if waypoints:
        waypoints[-1] = (gx, gy)
    else:
        waypoints = [(gx, gy)]

    print(f"[Planner] {len(waypoints)} waypoints: {waypoints}")
    return waypoints

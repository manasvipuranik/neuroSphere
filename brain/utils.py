"""
brain/utils.py — Coordinate helpers.
ONE place for all coordinate math. Nothing else uses raw math for this.

Coordinate convention (matches Webots NUE world):
  World X  = real X  (east/west)
  World Y  = real -Z (north/south, Webots Z is inverted)
  Grid cell = 1 metre square, origin at (0, 0)
"""

import math

CELL_SIZE = 1.0  # metres per grid cell


def world_to_grid(wx: float, wy: float) -> tuple[int, int]:
    """Convert world (x, y) to nearest grid cell (col, row)."""
    return round(wx / CELL_SIZE), round(wy / CELL_SIZE)


def grid_to_world(col: int, row: int) -> tuple[float, float]:
    """Convert grid cell (col, row) to world centre (x, y)."""
    return col * CELL_SIZE, row * CELL_SIZE


def distance(x1: float, y1: float, x2: float, y2: float) -> float:
    return math.hypot(x2 - x1, y2 - y1)


def normalize_angle(a: float) -> float:
    """Wrap angle to [-pi, pi]."""
    while a >  math.pi: a -= 2 * math.pi
    while a < -math.pi: a += 2 * math.pi
    return a

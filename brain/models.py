"""
brain/models.py — Simple data containers. No logic here.
"""

from dataclasses import dataclass, field


@dataclass
class RobotInfo:
    robot_id: str
    x: float = 0.0
    y: float = 0.0
    heading: float = 0.0
    battery: float = 100.0
    state: str = "IDLE"        # IDLE | MOVING | CHARGING
    task: str = ""
    stuck: bool = False

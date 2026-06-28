"""
communication/command_bus.py — Simple command queue (module-level singleton).
Brain puts commands here. WebotsAdapter drains them to Supervisor.
"""

from dataclasses import dataclass
from queue import Queue
from time import time
from uuid import uuid4


@dataclass
class RobotCommand:
    command_id: str
    timestamp: float
    robot_id: str
    command: str
    payload: dict


class CommandBus:
    def __init__(self):
        self._q: Queue = Queue()

    def publish(self, robot_id: str, command: str, payload: dict) -> RobotCommand:
        cmd = RobotCommand(str(uuid4()), time(), robot_id, command, payload)
        self._q.put(cmd)
        print(f"[CommandBus] → {robot_id} : {command}")
        return cmd

    def consume(self) -> RobotCommand | None:
        return None if self._q.empty() else self._q.get()

    def empty(self) -> bool:
        return self._q.empty()


# Module-level singleton — import this everywhere
bus = CommandBus()

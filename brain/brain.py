"""
brain/brain.py — Brain coordinator.

Responsibilities:
  - Receive robot position updates (from Supervisor via API)
  - Receive destination requests (from Dashboard/API)
  - Run A* path planning (via planner.py)
  - Store the result in world.py
  - Provide current waypoint when asked

Does NOT: control motors, rotate robot, read Webots devices.
"""

from brain import world, planner


def update_robot_state(robot_id: str, x: float, y: float, heading: float,
                        battery: float, state: str, task: str = "", stuck: bool = False):
    """Called by telemetry on every Supervisor tick."""
    world.update_robot(robot_id, x, y, heading, battery, state, task, stuck)


def assign_goal(robot_id: str, gx: float, gy: float) -> dict:
    """
    Assign a destination to a robot.
    Plans the path from current position → goal.
    Returns the command to send to Supervisor.
    """
    robot = world.get_robot(robot_id)
    if robot is None:
        return {"error": f"Unknown robot {robot_id}"}

    if robot.state == "MOVING":
        print(f"[Brain] {robot_id} already moving — reassigning to ({gx},{gy})")

    print(f"[Brain] {robot_id} current pos=({robot.x:.2f},{robot.y:.2f}) goal=({gx:.2f},{gy:.2f})")

    obstacles = world.get_obstacles()
    waypoints = planner.plan_path(robot.x, robot.y, gx, gy, obstacles)

    world.set_path(robot_id, waypoints, (gx, gy))
    world.add_event(f"{robot_id} assigned goal ({gx},{gy}) — {len(waypoints)} waypoints")

    # Return path as command for Supervisor
    path_payload = [{"x": wp[0], "y": wp[1]} for wp in waypoints]
    return {
        "robot":   robot_id,
        "command": "MOVE_PATH",
        "payload": {
            "path":  path_payload,
            "label": f"→({gx:.1f},{gy:.1f})",
        }
    }


def stop_robot(robot_id: str) -> dict:
    world.clear_path(robot_id)
    world.add_event(f"{robot_id} stopped")
    return {"robot": robot_id, "command": "STOP", "payload": {}}


def update_shelves(shelf_list: list):
    """Sync obstacle map from Supervisor telemetry."""
    world.set_shelves(shelf_list)

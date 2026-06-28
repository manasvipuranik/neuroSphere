"""
NeuroSphere OS — robot_controller.py  (sensor-free build)
===========================================================
Webots R2025a controller for Pioneer3DX robots R01–R04.

Design
------
  No GPS. No Compass. No sensors at all.

  The Supervisor reads each robot's world position via the Supervisor
  API (node.getPosition / node.getOrientation) and does ALL navigation
  math centrally. It then sends pre-computed wheel speeds to each robot.

  This controller's only jobs:
    1. Receive a JSON command from the Supervisor via Receiver.
    2. Apply the wheel velocities to the motors.
    3. Send a heartbeat back so the Supervisor knows the robot is alive.

Received command format (from Supervisor → robot):
    {"command": "DRIVE", "left": 2.3, "right": 2.3}
    {"command": "STOP"}
    {"command": "SPIN",  "left": -2.0, "right": 2.0}

Sent telemetry format (robot → Supervisor):
    {"robot_id": "R01", "state": "MOVING", "battery": 98.5}
"""

from controller import Robot
import json

# ── Constants ──────────────────────────────────────────────────────────────────
MAX_SPEED       = 5.0      # rad/s — Pioneer3DX wheel limit
BATTERY_DRAIN   = 0.008    # % per step while driving
BATTERY_IDLE    = 0.001    # % per step while idle
BATTERY_CHARGE  = 0.02     # % per step while charging
TELEMETRY_EVERY = 10       # send heartbeat every N steps

STATE_IDLE     = "IDLE"
STATE_MOVING   = "MOVING"
STATE_CHARGING = "CHARGING"


class RobotController:

    def __init__(self):
        self.robot = Robot()
        self.name  = self.robot.getName()          # "R01" … "R04"
        self.dt    = int(self.robot.getBasicTimeStep())   # int required

        # ── Motors (velocity-controlled) ──────────────────────────────────────
        self.left_motor  = self.robot.getDevice("left wheel")
        self.right_motor = self.robot.getDevice("right wheel")
        self.left_motor.setPosition(float("inf"))
        self.right_motor.setPosition(float("inf"))
        self.left_motor.setVelocity(0.0)
        self.right_motor.setVelocity(0.0)

        # ── Communication ─────────────────────────────────────────────────────
        self.receiver = self.robot.getDevice("receiver")
        self.emitter  = self.robot.getDevice("emitter")
        self.receiver.enable(self.dt)

        # ── Internal state ────────────────────────────────────────────────────
        self.state      = STATE_IDLE
        self.battery    = 100.0
        self.step_count = 0

        print(f"[{self.name}] Ready. dt={self.dt}ms")

    # ── Motors ─────────────────────────────────────────────────────────────────

    def drive(self, left: float, right: float):
        left  = max(-MAX_SPEED, min(MAX_SPEED, left))
        right = max(-MAX_SPEED, min(MAX_SPEED, right))
        self.left_motor.setVelocity(left)
        self.right_motor.setVelocity(right)
        self.state = STATE_MOVING if (abs(left) + abs(right)) > 0.01 else STATE_IDLE

    def stop(self):
        self.left_motor.setVelocity(0.0)
        self.right_motor.setVelocity(0.0)
        self.state = STATE_IDLE

    # ── Commands ───────────────────────────────────────────────────────────────

    def process_messages(self):
        while self.receiver.getQueueLength() > 0:
            raw = self.receiver.getString()
            self.receiver.nextPacket()
            try:
                msg = json.loads(raw.strip())
            except json.JSONDecodeError:
                continue

            cmd = msg.get("command", "")

            if cmd == "DRIVE":
                self.drive(msg.get("left", 0.0), msg.get("right", 0.0))

            elif cmd == "STOP":
                self.stop()

            elif cmd == "CHARGE":
                self.stop()
                self.state = STATE_CHARGING

            elif cmd == "SPIN":
                self.drive(msg.get("left", 0.0), msg.get("right", 0.0))

            # Unknown commands are silently ignored

    # ── Battery ────────────────────────────────────────────────────────────────

    def update_battery(self):
        if self.state == STATE_CHARGING:
            self.battery = min(100.0, self.battery + BATTERY_CHARGE)
        elif self.state == STATE_MOVING:
            self.battery = max(0.0,   self.battery - BATTERY_DRAIN)
        else:
            self.battery = max(0.0,   self.battery - BATTERY_IDLE)

        if self.battery < 5.0 and self.state != STATE_CHARGING:
            self.stop()
            self.state = STATE_IDLE   # Brain will handle low-battery response

    # ── Telemetry ──────────────────────────────────────────────────────────────

    def send_telemetry(self):
        packet = json.dumps({
            "robot_id": self.name,
            "state":    self.state,
            "battery":  round(self.battery, 2),
        })
        self.emitter.send(packet.encode("utf-8"))

    # ── Main loop ──────────────────────────────────────────────────────────────

    def run(self):
        print(f"[{self.name}] Entering main loop.")
        while self.robot.step(self.dt) != -1:
            self.step_count += 1
            self.process_messages()
            self.update_battery()
            if self.step_count % TELEMETRY_EVERY == 0:
                self.send_telemetry()


if __name__ == "__main__":
    RobotController().run()

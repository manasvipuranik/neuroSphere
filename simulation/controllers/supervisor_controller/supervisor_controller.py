"""
NeuroSphere v5 — supervisor_controller.py
==========================================
Responsibilities (ONLY these):
  1. Read robot GPS + compass via Supervisor API
  2. Send robot position/state to Brain via TCP
  3. Receive waypoint commands from Brain via TCP
  4. Navigate robot toward waypoint (PID differential drive)
  5. Send DRIVE commands to robot controller

Does NOT: plan paths, run A*, decide destinations, modify paths.
"""

from controller import Supervisor
import json
import math
import queue
import socket
import threading
import heapq  # kept for escape replan only

# ── Config ────────────────────────────────────────────────────────────────────
TCP_HOST = "127.0.0.1"
TCP_PORT = 9000

WAYPOINT_REACHED = 0.25    # metres — distance to consider waypoint reached
FINAL_REACHED    = 0.15    # metres — tighter threshold for the last waypoint
CRUISE_SPEED     = 4.8     # rad/s
APPROACH_SPEED   = 2.8     # rad/s — slower near waypoint
SLOW_ZONE        = 1.7     # metres — start slowing here (longer = smoother stop)
MAX_SPEED        = 5.0     # rad/s — match robot controller limit
TURN_GAIN        = 4.5     # heading correction gain
FORWARD_BIAS     = 0.0     # no forward movement until mostly facing waypoint
RAMP_RATE        = 0.5     # max speed change per step

STUCK_WINDOW     = 60      # steps before declaring stuck
STUCK_THRESHOLD  = 0.05    # metres moved to NOT be stuck
ESCAPE_STEPS     = 40      # steps to back up and turn when stuck

LOG_EVERY        = 200     # print summary every N steps
BATTERY_DRAIN    = 0.008    # % per step while moving
BATTERY_IDLE     = 0.001    # % per step while idle
BATTERY_CHARGE   = 0.02     # % per step while charging

ROBOT_CHANNELS = {"R01": 1, "R02": 2, "R03": 3, "R04": 4}


# ── Math helpers ──────────────────────────────────────────────────────────────

def wrap(a: float) -> float:
    """Wrap angle to [-pi, pi]."""
    while a >  math.pi: a -= 2 * math.pi
    while a < -math.pi: a += 2 * math.pi
    return a


def clamp(v: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, v))


# ── Per-robot state ───────────────────────────────────────────────────────────

class RobotState:
    def __init__(self, name: str):
        self.name             = name
        self.waypoints: list  = []        # [(x, y), ...] in world coords
        self.final_goal       = None      # (x, y) of last waypoint
        self.state            = "IDLE"    # IDLE | MOVING | CHARGING
        self.task             = ""
        self.battery          = 100.0
        self.cur_left         = 0.0       # ramped wheel speed
        self.cur_right        = 0.0
        self.pos_history: list = []
        self.escape_countdown = 0

    def ramp(self, tl: float, tr: float) -> tuple:
        """Smoothly ramp wheel speeds to target."""
        self.cur_left  += clamp(tl - self.cur_left,  -RAMP_RATE, RAMP_RATE)
        self.cur_right += clamp(tr - self.cur_right, -RAMP_RATE, RAMP_RATE)
        return self.cur_left, self.cur_right

    def update_battery(self):
        if self.state == "CHARGING":
            self.battery = min(100.0, self.battery + BATTERY_CHARGE)
        elif self.state == "MOVING":
            self.battery = max(0.0, self.battery - BATTERY_DRAIN)
        else:
            self.battery = max(0.0, self.battery - BATTERY_IDLE)

        if self.battery < 5.0 and self.state != "CHARGING":
            self.state = "IDLE"


# ── TCP server (listens for Brain connection) ─────────────────────────────────

class TCPServer:
    """Supervisor is the TCP server. Brain connects as client."""

    def __init__(self, host: str, port: int, cmd_queue: queue.Queue):
        self.host = host
        self.port = port
        self.cmd_queue = cmd_queue
        self._client = None
        self._lock = threading.Lock()

    def start(self):
        threading.Thread(target=self._serve, daemon=True).start()

    def _serve(self):
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        srv.bind((self.host, self.port))
        srv.listen(1)
        srv.settimeout(1.0)
        print(f"[Supervisor] TCP server on {self.host}:{self.port} — waiting for Brain")
        while True:
            try:
                client, addr = srv.accept()
                with self._lock:
                    self._client = client
                print(f"[Supervisor] Brain connected from {addr}")
                self._read(client)
                print("[Supervisor] Brain disconnected")
            except socket.timeout:
                continue

    def _read(self, client: socket.socket):
        buf = ""
        client.settimeout(0.005)
        while True:
            try:
                chunk = client.recv(65536).decode(errors="replace")
                if not chunk:
                    break
                buf += chunk
                while "\n" in buf:
                    line, buf = buf.split("\n", 1)
                    line = line.strip()
                    if line:
                        try:
                            self.cmd_queue.put_nowait(json.loads(line))
                        except Exception as e:
                            print(f"[Supervisor] JSON parse error: {e}")
            except socket.timeout:
                continue
            except OSError:
                break
        with self._lock:
            self._client = None

    def send(self, text: str):
        with self._lock:
            c = self._client
        if c:
            try:
                c.sendall((text + "\n").encode())
            except OSError:
                with self._lock:
                    self._client = None


# ── Main supervisor class ─────────────────────────────────────────────────────

class NeuroSphereSupervisor:

    def __init__(self):
        self.sv = Supervisor()
        self.dt = int(self.sv.getBasicTimeStep())

        # Discover robot nodes
        self.nodes: dict  = {}
        self.states: dict = {}
        for name in ROBOT_CHANNELS:
            node = self.sv.getFromDef(name)
            if node is None:
                print(f"[Supervisor] WARNING: DEF '{name}' not found — skipped")
            else:
                self.nodes[name]  = node
                self.states[name] = RobotState(name)
                print(f"[Supervisor] Robot loaded: {name}")

        # Emitter / Receiver for robot controller communication
        self.emitter  = self.sv.getDevice("supervisor_emitter")
        self.receiver = self.sv.getDevice("supervisor_receiver")
        self.receiver.enable(self.dt)

        # Discover shelf obstacles (for stuck-escape replan only)
        self._shelf_cells = self._discover_shelves()

        # Command queue from Brain
        self.cmd_queue = queue.Queue()
        self.tcp = TCPServer(TCP_HOST, TCP_PORT, self.cmd_queue)
        self.tcp.start()

        self.step_count = 0
        print("[Supervisor] Ready — all robots IDLE")

    # ── Shelf discovery (used for stuck escape only) ──────────────────────────

    def _discover_shelves(self) -> set:
        cells = set()
        for col in "ABCDEFGH":
            for row in range(1, 20):
                node = self.sv.getFromDef(f"SHELF_{col}{row}")
                if node:
                    pos = node.getPosition()
                    cx, cy = round(pos[0]), round(-pos[2])
                    for dx in (-1, 0, 1):
                        for dy in (-1, 0, 1):
                            cells.add((cx + dx, cy + dy))
        print(f"[Supervisor] {len(cells)} shelf obstacle cells found")
        return cells

    # ── Pose reading ──────────────────────────────────────────────────────────

    def get_pose(self, name: str) -> tuple:
        """Returns (x, y, heading) in world coordinates."""
        node = self.nodes[name]
        pos  = node.getPosition()
        mat  = node.getOrientation()
        bx   = pos[0]
        by   = -pos[2]                   # Webots Z is inverted → dashboard Y
        # Orientation matrix is row-major. Forward is local +X axis in world coords.
        # Use first column (m11, m21, m31) and invert Webots Z for world Y heading.
        heading = math.atan2(-mat[6], mat[0])
        return bx, by, heading

    # ── Motor commands to robot controller ────────────────────────────────────

    def send_drive(self, name: str, left: float, right: float):
        self.emitter.setChannel(ROBOT_CHANNELS[name])
        msg = json.dumps({"command": "DRIVE",
                          "left": round(left, 3),
                          "right": round(right, 3)})
        self.emitter.send(msg.encode("utf-8"))

    def send_stop(self, name: str):
        self.emitter.setChannel(ROBOT_CHANNELS[name])
        self.emitter.send(json.dumps({"command": "STOP"}).encode("utf-8"))

    # ── Stuck detection ───────────────────────────────────────────────────────

    def _is_stuck(self, rs: RobotState, bx: float, by: float) -> bool:
        rs.pos_history.append((bx, by))
        if len(rs.pos_history) > STUCK_WINDOW:
            rs.pos_history.pop(0)
        if len(rs.pos_history) < STUCK_WINDOW:
            return False
        old  = rs.pos_history[0]
        dist = math.hypot(bx - old[0], by - old[1])
        return dist < STUCK_THRESHOLD

    # ── Stuck escape ──────────────────────────────────────────────────────────

    def _start_escape(self, name: str):
        rs = self.states[name]
        rs.escape_countdown = ESCAPE_STEPS
        rs.pos_history.clear()
        rs.cur_left = rs.cur_right = 0.0
        print(f"[Supervisor] {name} STUCK — starting escape maneuver")

    def _run_escape(self, name: str) -> bool:
        rs = self.states[name]
        if rs.escape_countdown <= 0:
            return False
        rs.escape_countdown -= 1
        half = ESCAPE_STEPS // 2
        if rs.escape_countdown > half:
            # Back up
            tl, tr = rs.ramp(-APPROACH_SPEED * 0.8, -APPROACH_SPEED * 0.8)
        else:
            # Turn
            tl, tr = rs.ramp(APPROACH_SPEED * 0.6, -APPROACH_SPEED * 0.6)
        self.send_drive(name, tl, tr)
        return True

    # ── Navigation core ───────────────────────────────────────────────────────

    def navigate(self, name: str):
        """
        Move robot toward current waypoint.
        Logs heading error and distance for debugging.
        """
        rs = self.states[name]

        # Escape takes priority
        if rs.escape_countdown > 0:
            self._run_escape(name)
            return

        # No waypoints — stop
        if not rs.waypoints:
            tl, tr = rs.ramp(0.0, 0.0)
            self.send_drive(name, tl, tr)
            if abs(tl) < 0.05 and abs(tr) < 0.05:
                self.send_stop(name)
                rs.state = "IDLE"
                rs.task  = ""
            return

        rs.state = "MOVING"
        bx, by, heading = self.get_pose(name)

        # Stuck check
        if self._is_stuck(rs, bx, by):
            self._start_escape(name)
            return

        tx, ty = rs.waypoints[0]
        dx = tx - bx
        dy = ty - by
        dist = math.hypot(dx, dy)

        # Lookahead: skip to next waypoint if very close and there's more
        if dist < WAYPOINT_REACHED * 2.5 and len(rs.waypoints) > 1:
            rs.waypoints.pop(0)
            tx, ty = rs.waypoints[0]
            dx = tx - bx; dy = ty - by
            dist = math.hypot(dx, dy)

        # Reached waypoint — tighter threshold for the final one
        is_final  = len(rs.waypoints) == 1
        threshold = 0.20 if is_final else WAYPOINT_REACHED
        if dist < threshold:
            rs.waypoints.pop(0)
            if not rs.waypoints:
                rs.final_goal = None
                rs.state      = "IDLE"
                rs.task       = ""
                self.send_stop(name)
                print(f"[Supervisor] {name} reached goal → IDLE")
            return

        # Heading error
        desired = math.atan2(dy, dx)
        err     = wrap(desired - heading)

        # If heading error > 30° rotate in place first — avoids overshooting while still moving naturally
        if abs(err) > math.pi / 6:
            turn_speed = clamp(TURN_GAIN * err, -MAX_SPEED, MAX_SPEED)
            sl, sr = rs.ramp(-turn_speed, turn_speed)
            self.send_drive(name, sl, sr)
            if self.step_count % 30 == 0:
                print(f"[Supervisor] {name} TURNING err={math.degrees(err):.1f}°")
            return

        # Speed (slow near waypoint)
        if dist > SLOW_ZONE:
            speed = CRUISE_SPEED
        else:
            t = dist / SLOW_ZONE
            speed = APPROACH_SPEED + (CRUISE_SPEED - APPROACH_SPEED) * (t * t)

        # Forward speed scales with alignment — natural Pioneer-like curving
        heading_factor = max(0.2, math.cos(err))
        fwd  = speed * heading_factor
        turn = TURN_GAIN * err

        raw_l = clamp(fwd - turn, -MAX_SPEED, MAX_SPEED)
        raw_r = clamp(fwd + turn, -MAX_SPEED, MAX_SPEED)
        sl, sr = rs.ramp(raw_l, raw_r)
        self.send_drive(name, sl, sr)

        # Debug log every few steps
        if self.step_count % 30 == 0:
            print(f"[Supervisor] {name} pos=({bx:.2f},{by:.2f}) "
                  f"wp=({tx:.2f},{ty:.2f}) dist={dist:.2f} "
                  f"err={math.degrees(err):.1f}° "
                  f"L={sl:.2f} R={sr:.2f}")

    # ── Command dispatch (from Brain) ─────────────────────────────────────────

    def dispatch(self, msg: dict):
        robot_id = msg.get("robot", "")
        command  = msg.get("command", "")
        payload  = msg.get("payload", {})

        if robot_id not in self.states:
            print(f"[Supervisor] Unknown robot: {robot_id}")
            return

        rs = self.states[robot_id]

        if command == "MOVE_PATH":
            # Brain sends pre-planned waypoints — just follow them
            path = payload.get("path", [])
            if not path:
                print(f"[Supervisor] {robot_id}: MOVE_PATH with empty path")
                return
            rs.waypoints        = [(p["x"], p["y"]) for p in path]
            rs.final_goal       = rs.waypoints[-1]
            rs.state            = "MOVING"
            rs.task             = payload.get("label", "Mission")
            rs.escape_countdown = 0
            rs.pos_history.clear()
            rs.cur_left = rs.cur_right = 0.0
            print(f"[Supervisor] {robot_id} MOVE_PATH "
                  f"{len(rs.waypoints)} waypoints → {rs.final_goal}")

        elif command == "MOVE_TO":
            # Direct move — Supervisor follows straight line (Brain already planned)
            gx = float(payload.get("x", 0))
            gy = float(payload.get("y", 0))
            rs.waypoints        = [(gx, gy)]
            rs.final_goal       = (gx, gy)
            rs.state            = "MOVING"
            rs.task             = payload.get("label", f"→({gx:.1f},{gy:.1f})")
            rs.escape_countdown = 0
            rs.pos_history.clear()
            rs.cur_left = rs.cur_right = 0.0
            print(f"[Supervisor] {robot_id} MOVE_TO ({gx},{gy})")

        elif command == "STOP":
            rs.waypoints        = []
            rs.final_goal       = None
            rs.state            = "IDLE"
            rs.task             = ""
            rs.escape_countdown = 0
            rs.cur_left = rs.cur_right = 0.0
            self.send_stop(robot_id)
            print(f"[Supervisor] {robot_id} STOP")

        elif command == "CHARGE":
            rs.waypoints  = []
            rs.final_goal = None
            rs.state      = "CHARGING"
            rs.task       = "Charging"
            self.send_stop(robot_id)
            self.emitter.setChannel(ROBOT_CHANNELS[robot_id])
            self.emitter.send(json.dumps({"command": "CHARGE"}).encode())
            print(f"[Supervisor] {robot_id} CHARGE")

    # ── Robot heartbeats ──────────────────────────────────────────────────────

    def collect_heartbeats(self):
        while self.receiver.getQueueLength() > 0:
            try:
                raw = self.receiver.getString()
                self.receiver.nextPacket()
                hb  = json.loads(raw.strip())
                rid = hb.get("robot_id", "")
                if rid in self.states:
                    self.states[rid].battery = hb.get("battery", 100.0)
            except Exception:
                try: self.receiver.nextPacket()
                except: pass

    # ── Telemetry snapshot (sent to Brain) ────────────────────────────────────

    def telemetry_snapshot(self) -> dict:
        robots = []
        for name in self.nodes:
            rs = self.states.get(name)
            if rs is None:
                continue
            try:
                bx, by, hdg = self.get_pose(name)
            except Exception:
                bx, by, hdg = 0.0, 0.0, 0.0
            robots.append({
                "robot_id": name,
                "x":        round(bx, 3),
                "y":        round(by, 3),
                "heading":  round(hdg, 4),
                "battery":  round(rs.battery, 2),
                "state":    rs.state,
                "task":     rs.task,
                "stuck":    rs.escape_countdown > 0,
                "speed_l":  round(rs.cur_left,  2),
                "speed_r":  round(rs.cur_right, 2),
            })
        shelves = [{"x": k[0], "y": k[1]} for k in self._shelf_cells]
        return {
            "robots":            robots,
            "dynamic_obstacles": [],
            "shelves":           shelves,
        }

    # ── Main loop ─────────────────────────────────────────────────────────────

    def run(self):
        print("[Supervisor] Entering main loop — all robots IDLE.")
        while self.sv.step(self.dt) != -1:
            self.step_count += 1

            # Drain Brain commands
            while not self.cmd_queue.empty():
                try:
                    self.dispatch(self.cmd_queue.get_nowait())
                except queue.Empty:
                    break

            # Navigate all active robots and update battery
            for name in self.nodes:
                rs = self.states[name]
                if rs.state == "MOVING" or rs.escape_countdown > 0:
                    self.navigate(name)
                rs.update_battery()

            self.collect_heartbeats()

            # Send telemetry to Brain
            snap = self.telemetry_snapshot()
            self.tcp.send(json.dumps(snap))

            # Periodic summary log
            if self.step_count % LOG_EVERY == 0:
                summary = "  ".join(
                    f"{r['robot_id']}:{r['state']}({r['x']:.1f},{r['y']:.1f})"
                    for r in snap["robots"]
                )
                print(f"[Supervisor] step={self.step_count} | {summary}")


if __name__ == "__main__":
    NeuroSphereSupervisor().run()

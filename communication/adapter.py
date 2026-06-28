"""
communication/adapter.py — TCP adapter between Brain and Supervisor.

Brain is the TCP CLIENT (connects to Supervisor on port 9000).
  Sends:  commands (JSON lines)  Brain → Supervisor
  Receives: telemetry (JSON lines)  Supervisor → Brain
"""

import json
import socket
import threading
import time

from communication.command_bus import CommandBus


class WebotsAdapter:

    def __init__(self, command_bus: CommandBus,
                 host: str = "127.0.0.1", port: int = 9000):
        self.command_bus = command_bus
        self.host = host
        self.port = port
        self._sock = None
        self._running = False
        self._lock = threading.Lock()

    def start(self):
        threading.Thread(target=self._connect_loop, daemon=True, name="WebotsAdapter").start()

    # ── Internal ──────────────────────────────────────────────────────────────

    def _connect_loop(self):
        while True:
            sock = None
            try:
                sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                sock.connect((self.host, self.port))
                sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                with self._lock:
                    self._sock = sock
                    self._running = True
                print(f"[Adapter] Connected to Supervisor @ {self.host}:{self.port}")

                recv_t = threading.Thread(target=self._recv_loop, args=(sock,), daemon=True)
                send_t = threading.Thread(target=self._send_loop, args=(sock,), daemon=True)
                recv_t.start()
                send_t.start()
                recv_t.join()

                with self._lock:
                    self._running = False
                print("[Adapter] Disconnected — retrying in 2 s…")

            except ConnectionRefusedError:
                print("[Adapter] Supervisor not ready yet…")
            except Exception as e:
                print(f"[Adapter] Error: {e}")
            finally:
                if sock:
                    try: sock.close()
                    except: pass
            time.sleep(2)

    def _send_loop(self, sock: socket.socket):
        """Drain CommandBus and send each command to Supervisor."""
        while self._running:
            cmd = self.command_bus.consume()
            if cmd is None:
                time.sleep(0.02)
                continue
            packet = json.dumps({
                "robot":   cmd.robot_id,
                "command": cmd.command,
                "payload": cmd.payload,
            }) + "\n"
            try:
                sock.sendall(packet.encode())
                print(f"[Adapter] Sent to Supervisor: {cmd.robot_id} {cmd.command}")
            except Exception as e:
                print(f"[Adapter] Send error: {e}")
                self._running = False
                return

    def _recv_loop(self, sock: socket.socket):
        """Receive telemetry from Supervisor and push to Brain/Dashboard."""
        buf = ""
        sock.settimeout(1.0)
        while self._running:
            try:
                data = sock.recv(65536)
                if not data:
                    break
                buf += data.decode(errors="replace")
                while "\n" in buf:
                    line, buf = buf.split("\n", 1)
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        snap = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    # Push to WebSocket layer (updates Brain world + dashboard)
                    try:
                        from api.websocket import set_webots_snapshot
                        set_webots_snapshot(snap)
                    except Exception:
                        pass

            except socket.timeout:
                continue
            except Exception as e:
                print(f"[Adapter] Recv error: {e}")
                break
        self._running = False

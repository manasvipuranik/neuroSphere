# NeuroSphere v5 — Clean Architecture

## Architecture

```
Brain (FastAPI)
    ↓ TCP port 9000
Supervisor (Webots)
    ↓ Emitter/Receiver
Robot Controller (Webots)
```

### Layer Responsibilities

| Layer | Does | Never Does |
|---|---|---|
| **Brain** | A* planning, waypoint generation, state storage | Motor control, Webots API |
| **Supervisor** | Read GPS/compass, send to Brain, navigate toward waypoints | Path planning, A*, decisions |
| **Robot Controller** | Apply wheel speeds from Supervisor | Planning, navigation |

## File Structure

```
NeuroSphere_v5/
├── brain/
│   ├── brain.py      # coordinator — assign goals, trigger planner
│   ├── planner.py    # A* + smoothing + waypoint generation
│   ├── world.py      # single source of truth for robot state + map
│   ├── models.py     # simple data classes
│   └── utils.py      # coordinate conversions (ONE place only)
├── api/
│   ├── main.py       # FastAPI entry point
│   ├── routes.py     # REST endpoints
│   └── websocket.py  # 10 Hz dashboard push
├── communication/
│   ├── adapter.py    # TCP client connecting to Supervisor
│   └── command_bus.py
├── dashboard/        # unchanged frontend
└── simulation/
    └── controllers/
        ├── supervisor_controller/   # REWRITTEN — clean bridge
        └── robot_controller/       # UNCHANGED
```

## Coordinate System

One coordinate convention everywhere:
- **World X** = Webots X
- **World Y** = -Webots Z  (Webots Z is north/south, inverted)
- **Grid cell** = 1 metre square
- Conversion: `brain/utils.py` only — nowhere else

## Running

### 1. Start Webots
Open `simulation/worlds/neurosphere_warehouse.wbt`

### 2. Start Brain
```bash
pip install -r requirements.txt
bash run.sh
```

### 3. Open Dashboard
http://localhost:8000/dashboard/

## API

| Endpoint | Method | Description |
|---|---|---|
| `/robot/{id}/move` | POST | Move robot to (x, y) |
| `/robot/{id}/stop` | POST | Stop robot |
| `/robot/{id}/charge` | POST | Send to charge |
| `/stop_all` | POST | Emergency stop all |
| `/fleet` | GET | All robot states |
| `/events` | GET | Event log |
| `/ws` | WebSocket | 10 Hz live updates |

### Move Example
```bash
curl -X POST http://localhost:8000/robot/R01/move \
  -H "Content-Type: application/json" \
  -d '{"x": 2.0, "y": 5.0}'
```

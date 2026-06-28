"""
api/main.py — FastAPI entry point.
"""

import os
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from api.routes import router as api_router
from api.websocket import router as ws_router
from communication.command_bus import bus       # same singleton
from communication.adapter import WebotsAdapter


@asynccontextmanager
async def lifespan(app: FastAPI):
    print("=" * 50)
    print("  NeuroSphere v5 — Clean Architecture")
    print("=" * 50)
    adapter = WebotsAdapter(bus)
    adapter.start()
    print("  WebotsAdapter started — waiting for Supervisor…")
    print("  Dashboard: http://localhost:8000/dashboard/")
    print("=" * 50)
    yield
    print("[NeuroSphere] Shutdown.")


app = FastAPI(title="NeuroSphere v5", version="5.0.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(api_router)
app.include_router(ws_router)

_dash = os.path.join(os.path.dirname(__file__), "..", "dashboard")
if os.path.isdir(_dash):
    app.mount("/dashboard", StaticFiles(directory=_dash, html=True), name="dashboard")


@app.get("/")
def root():
    return {"project": "NeuroSphere v5", "dashboard": "/dashboard/"}

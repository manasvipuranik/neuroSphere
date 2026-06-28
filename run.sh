#!/bin/bash
# NeuroSphere v5 — Start Brain server
set -e
cd "$(dirname "$0")"
echo "Starting NeuroSphere v5..."
echo "Dashboard: http://localhost:8000/dashboard/"
echo "API docs:  http://localhost:8000/docs"
echo ""
python -m uvicorn api.main:app --host 0.0.0.0 --port 8000 --reload

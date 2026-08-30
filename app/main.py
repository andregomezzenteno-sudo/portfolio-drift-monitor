from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pathlib import Path

from app.db import engine
from app.queries import (
    aum_by_risk_tier,
    concentration_alerts,
    latest_drift_by_client,
    persistent_drift_streaks,
)

app = FastAPI(title="Portfolio Drift Monitor")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["GET"],
    allow_headers=["*"],
)


@app.get("/api/drift")
def get_drift():
    with engine.connect() as conn:
        return latest_drift_by_client(conn)


@app.get("/api/concentration")
def get_concentration(threshold: float = 25.0):
    with engine.connect() as conn:
        return concentration_alerts(conn, threshold)


@app.get("/api/aum-by-tier")
def get_aum_by_tier():
    with engine.connect() as conn:
        return aum_by_risk_tier(conn)


@app.get("/api/persistent-drift")
def get_persistent_drift():
    with engine.connect() as conn:
        return persistent_drift_streaks(conn)


static_dir = Path(__file__).resolve().parent.parent / "static"
app.mount("/", StaticFiles(directory=static_dir, html=True), name="static")

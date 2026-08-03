"""
AMS Estimation Web — Option 2 backend
======================================
Serves the HTML app + provides save/list/get REST endpoints backed by SQLite.

Run:
    uvicorn server:app --host 0.0.0.0 --port 8001 --reload

Endpoints:
    GET  /app                    — serve app.html
    GET  /health                 — health check
    POST /api/estimates          — save estimate
    GET  /api/estimates          — list estimates (newest first)
    GET  /api/estimates/{id}     — get full detail
    DELETE /api/estimates/{id}   — delete estimate
"""
from __future__ import annotations
import json
import os
import pathlib
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import List, Optional

from fastapi import FastAPI, HTTPException, Query, Depends
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import (
    Column, Integer, String, Float, Text, DateTime,
    create_engine, desc
)
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
_HERE = pathlib.Path(__file__).parent
_HTML = _HERE / "app.html"
_DB   = _HERE / "ams_estimates.db"

# ---------------------------------------------------------------------------
# Database
# ---------------------------------------------------------------------------
DATABASE_URL = os.getenv("DATABASE_URL", f"sqlite:///{_DB}")
_connect_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}
engine = create_engine(DATABASE_URL, connect_args=_connect_args)
SessionLocal = sessionmaker(bind=engine, autocommit=False, autoflush=False)


class Base(DeclarativeBase):
    pass


class EstimateRecord(Base):
    __tablename__ = "estimates"
    id              = Column(Integer, primary_key=True, autoincrement=True)
    client_name     = Column(String(200), default="")
    created_by      = Column(String(200), default="")
    notes           = Column(Text, default="")
    created_at      = Column(DateTime, default=lambda: datetime.now(timezone.utc))
    total_tickets   = Column(Integer, default=0)
    annual_cost_usd = Column(Float, default=0.0)
    fte_saved       = Column(Float, default=0.0)
    automation_rate = Column(Float, default=0.0)
    inputs_json     = Column(Text, nullable=False)
    results_json    = Column(Text, nullable=False)


def init_db():
    Base.metadata.create_all(bind=engine)


def get_db():
    db: Session = SessionLocal()
    try:
        yield db
    finally:
        db.close()

# ---------------------------------------------------------------------------
# Pydantic schemas
# ---------------------------------------------------------------------------
class SaveRequest(BaseModel):
    client_name:  str = Field("", description="Client or opportunity name")
    created_by:   str = Field("", description="Estimator name or email")
    notes:        str = Field("", description="Free-text notes")
    inputs:       dict = Field(..., description="Full EstimationInput as JSON object")
    results:      dict = Field(..., description="Full EstimationResult as JSON object")


class EstimateSummary(BaseModel):
    id:             int
    client_name:    str
    created_by:     str
    notes:          str
    created_at:     datetime
    total_tickets:  int
    annual_cost_usd: float
    fte_saved:       float
    automation_rate: float
    model_config = {"from_attributes": True}


class EstimateDetail(EstimateSummary):
    inputs:  dict
    results: dict
    model_config = {"from_attributes": True}


# ---------------------------------------------------------------------------
# Lifespan
# ---------------------------------------------------------------------------
@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    print("\n" + "=" * 55)
    print("  AMS Estimation Web  —  Option 2")
    print("=" * 55)
    print("  HTML App  :  http://localhost:8001/app")
    print("  API docs  :  http://localhost:8001/docs")
    print("  Estimates :  http://localhost:8001/api/estimates")
    print("  Health    :  http://localhost:8001/health")
    print("=" * 55 + "\n")
    yield


# ---------------------------------------------------------------------------
# App
# ---------------------------------------------------------------------------
app = FastAPI(
    lifespan=lifespan,
    title="AMS Estimation Web",
    description=(
        "Option 2: Hosted AMS estimation app with central DB storage.\n\n"
        "Open /app in your browser. Save estimates via the Save button."
    ),
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["GET", "POST", "DELETE"],
    allow_headers=["*"],
)


# ---------------------------------------------------------------------------
# Serve HTML
# ---------------------------------------------------------------------------
@app.get("/app", include_in_schema=False)
def serve_app():
    if not _HTML.exists():
        raise HTTPException(status_code=404, detail="app.html not found next to server.py")
    return FileResponse(str(_HTML), media_type="text/html")


@app.get("/", include_in_schema=False)
def root_redirect():
    from fastapi.responses import RedirectResponse
    return RedirectResponse(url="/app")


# ---------------------------------------------------------------------------
# Health
# ---------------------------------------------------------------------------
@app.get("/health", tags=["System"])
def health():
    return {"status": "ok", "app": "/app", "db": str(_DB)}


# ---------------------------------------------------------------------------
# Save estimate
# ---------------------------------------------------------------------------
@app.post("/api/estimates", response_model=EstimateSummary, tags=["Estimates"])
def save_estimate(req: SaveRequest, db: Session = Depends(get_db)):
    """Save inputs + results to the DB. Returns summary row with auto-assigned id."""
    results = req.results
    rec = EstimateRecord(
        client_name=req.client_name,
        created_by=req.created_by,
        notes=req.notes or "",
        created_at=datetime.now(timezone.utc),
        total_tickets=int(results.get("total_monthly_tickets", 0)),
        annual_cost_usd=float(results.get("total_annual_cost", 0)),
        fte_saved=float(results.get("fte_saved", 0)),
        automation_rate=float(results.get("automation_rate_pct", 0)),
        inputs_json=json.dumps(req.inputs),
        results_json=json.dumps(req.results),
    )
    db.add(rec)
    db.commit()
    db.refresh(rec)
    return EstimateSummary(
        id=rec.id, client_name=rec.client_name, created_by=rec.created_by,
        notes=rec.notes or "", created_at=rec.created_at,
        total_tickets=rec.total_tickets, annual_cost_usd=rec.annual_cost_usd,
        fte_saved=rec.fte_saved, automation_rate=rec.automation_rate,
    )


# ---------------------------------------------------------------------------
# List estimates
# ---------------------------------------------------------------------------
@app.get("/api/estimates", response_model=List[EstimateSummary], tags=["Estimates"])
def list_estimates(
    client_name: Optional[str] = Query(None),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
):
    """List saved estimates newest-first. Filter by client_name (partial match)."""
    q = db.query(EstimateRecord)
    if client_name:
        q = q.filter(EstimateRecord.client_name.ilike(f"%{client_name}%"))
    rows = q.order_by(desc(EstimateRecord.created_at)).offset(offset).limit(limit).all()
    return [
        EstimateSummary(
            id=r.id, client_name=r.client_name, created_by=r.created_by,
            notes=r.notes or "", created_at=r.created_at,
            total_tickets=r.total_tickets, annual_cost_usd=r.annual_cost_usd,
            fte_saved=r.fte_saved, automation_rate=r.automation_rate,
        )
        for r in rows
    ]


# ---------------------------------------------------------------------------
# Get one estimate
# ---------------------------------------------------------------------------
@app.get("/api/estimates/{estimate_id}", response_model=EstimateDetail, tags=["Estimates"])
def get_estimate(estimate_id: int, db: Session = Depends(get_db)):
    """Return full inputs + results for one saved estimate."""
    rec = db.query(EstimateRecord).filter(EstimateRecord.id == estimate_id).first()
    if not rec:
        raise HTTPException(status_code=404, detail=f"Estimate {estimate_id} not found")
    return EstimateDetail(
        id=rec.id, client_name=rec.client_name, created_by=rec.created_by,
        notes=rec.notes or "", created_at=rec.created_at,
        total_tickets=rec.total_tickets, annual_cost_usd=rec.annual_cost_usd,
        fte_saved=rec.fte_saved, automation_rate=rec.automation_rate,
        inputs=json.loads(rec.inputs_json),
        results=json.loads(rec.results_json),
    )


# ---------------------------------------------------------------------------
# Delete estimate
# ---------------------------------------------------------------------------
@app.delete("/api/estimates/{estimate_id}", tags=["Estimates"])
def delete_estimate(estimate_id: int, db: Session = Depends(get_db)):
    """Delete a saved estimate."""
    rec = db.query(EstimateRecord).filter(EstimateRecord.id == estimate_id).first()
    if not rec:
        raise HTTPException(status_code=404, detail=f"Estimate {estimate_id} not found")
    db.delete(rec)
    db.commit()
    return {"deleted": estimate_id}

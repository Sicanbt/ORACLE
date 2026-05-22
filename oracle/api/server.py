"""FastAPI server for ORACLE."""
import logging
from datetime import datetime
from typing import Optional
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from ..core.orchestrator import OracleOrchestrator
from ..core.config import OracleConfig
from ..data.models import ReasoningTrace

logger = logging.getLogger(__name__)
app = FastAPI(title="ORACLE", description="AI-powered market intelligence agent", version="1.0.0")

_config = OracleConfig.from_env()
_orchestrator = OracleOrchestrator(_config)
_traces: dict[str, ReasoningTrace] = {}


class AnalyzeRequest(BaseModel):
    asset: str
    timeframe: Optional[str] = "4h"


@app.post("/analyze")
async def analyze(req: AnalyzeRequest):
    try:
        trace = await _orchestrator.run(req.asset)
        _traces[trace.id] = trace
        return trace.final_signal
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/signals")
async def list_signals():
    return [t.final_signal for t in _traces.values() if t.final_signal]


@app.get("/trace/{trace_id}")
async def get_trace(trace_id: str):
    trace = _traces.get(trace_id)
    if not trace:
        raise HTTPException(status_code=404, detail="Trace not found")
    return trace


@app.get("/health")
async def health():
    return {"status": "ok", "timestamp": datetime.utcnow().isoformat(), "traces_cached": len(_traces)}

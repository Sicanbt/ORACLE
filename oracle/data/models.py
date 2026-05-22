"""Pydantic models for ORACLE data pipeline."""
from datetime import datetime
from enum import Enum
from typing import Any, Optional
from pydantic import BaseModel, Field
import uuid


class SignalType(str, Enum):
    BUY = "BUY"
    SELL = "SELL"
    HOLD = "HOLD"


class RiskLevel(str, Enum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    EXTREME = "EXTREME"


class MarketData(BaseModel):
    asset: str
    price_usd: float
    price_change_24h: float
    volume_24h: float
    market_cap: float
    whale_inflow_6h: float = 0.0
    whale_outflow_6h: float = 0.0
    defi_tvl: Optional[float] = None
    funding_rate: Optional[float] = None
    open_interest: Optional[float] = None
    timestamp: datetime = Field(default_factory=datetime.utcnow)


class SentimentData(BaseModel):
    asset: str
    score: float = Field(ge=-1.0, le=1.0)  # -1 bearish, +1 bullish
    news_headlines: list[str] = []
    social_mentions_24h: int = 0
    fear_greed_index: Optional[int] = None
    timestamp: datetime = Field(default_factory=datetime.utcnow)


class ReasoningStep(BaseModel):
    agent: str
    step: int
    thought: str
    conclusion: str
    timestamp: datetime = Field(default_factory=datetime.utcnow)
    duration_ms: int = 0


class AnalystReport(BaseModel):
    asset: str
    reasoning_steps: list[ReasoningStep] = []
    key_signals: list[str] = []
    bullish_factors: list[str] = []
    bearish_factors: list[str] = []
    preliminary_signal: SignalType
    preliminary_confidence: float = Field(ge=0.0, le=100.0)
    raw_reasoning: str = ""
    timestamp: datetime = Field(default_factory=datetime.utcnow)


class ValidationResult(BaseModel):
    original_signal: SignalType
    original_confidence: float
    challenges: list[str] = []
    upheld_factors: list[str] = []
    adjusted_confidence: float = Field(ge=0.0, le=100.0)
    validator_notes: str = ""
    risk_flags: list[str] = []
    timestamp: datetime = Field(default_factory=datetime.utcnow)


class TradingSignal(BaseModel):
    id: str = Field(default_factory=lambda: f"oracle-{datetime.utcnow().strftime('%Y%m%d')}-{uuid.uuid4().hex[:6]}")
    asset: str
    signal: SignalType
    confidence: float = Field(ge=0.0, le=100.0)
    risk_level: RiskLevel
    entry_target: Optional[float] = None
    exit_target: Optional[float] = None
    stop_loss: Optional[float] = None
    reasoning_summary: str = ""
    trace_id: str = ""
    generated_at: datetime = Field(default_factory=datetime.utcnow)
    valid_until: Optional[datetime] = None


class ReasoningTrace(BaseModel):
    id: str = Field(default_factory=lambda: f"trace-{uuid.uuid4().hex[:8]}")
    asset: str
    market_data: Optional[MarketData] = None
    sentiment_data: Optional[SentimentData] = None
    analyst_report: Optional[AnalystReport] = None
    validation_result: Optional[ValidationResult] = None
    final_signal: Optional[TradingSignal] = None
    total_duration_ms: int = 0
    created_at: datetime = Field(default_factory=datetime.utcnow)

    def to_markdown(self) -> str:
        lines = [f"# ORACLE Reasoning Trace — {self.asset}", f"**ID:** {self.id}", f"**Created:** {self.created_at.isoformat()}", ""]
        if self.analyst_report:
            lines += ["## Analyst Reasoning", ""]
            for step in self.analyst_report.reasoning_steps:
                lines += [f"**Step {step.step} [{step.agent}]**", f"> {step.thought}", f"→ {step.conclusion}", ""]
        if self.validation_result:
            lines += ["## Validator Challenges", ""]
            for c in self.validation_result.challenges:
                lines += [f"- ⚠️ {c}"]
            lines += [f"", f"**Confidence adjusted:** {self.validation_result.original_confidence:.0f}% → {self.validation_result.adjusted_confidence:.0f}%", ""]
        if self.final_signal:
            lines += ["## Final Signal", f"**{self.final_signal.signal}** {self.asset} @ ${self.final_signal.entry_target}", f"Confidence: {self.final_signal.confidence:.0f}% | Risk: {self.final_signal.risk_level}", ""]
        return "\n".join(lines)

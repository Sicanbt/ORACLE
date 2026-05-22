"""
ReasoningTrace — full audit trail for each ORACLE pipeline run.

Every agent appends a TraceStep recording its inputs, outputs, reasoning,
and timing. The complete trace is stored in Redis and exportable to JSON
or Markdown for human review.
"""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from typing import Any, Optional

from pydantic import BaseModel, Field

from oracle.data.cache import Cache

logger = logging.getLogger(__name__)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class TraceStep(BaseModel):
    """A single agent step recorded in the reasoning trace."""

    step_id: str
    agent_name: str
    step_name: str
    started_at: datetime
    ended_at: Optional[datetime] = None
    duration_ms: float = 0.0

    # Inputs / outputs (serializable dicts)
    inputs: dict[str, Any] = Field(default_factory=dict)
    outputs: dict[str, Any] = Field(default_factory=dict)

    # Human-readable reasoning
    reasoning: str = ""
    summary: str = ""

    # Status
    success: bool = True
    error: Optional[str] = None

    def finish(self, outputs: dict[str, Any], reasoning: str = "", summary: str = "") -> None:
        """Mark the step as complete and record outputs."""
        self.ended_at = _utcnow()
        self.duration_ms = (
            (self.ended_at - self.started_at).total_seconds() * 1000
        )
        self.outputs = outputs
        self.reasoning = reasoning
        self.summary = summary

    def fail(self, error: str) -> None:
        """Mark the step as failed."""
        self.ended_at = _utcnow()
        self.duration_ms = (
            (self.ended_at - self.started_at).total_seconds() * 1000
        )
        self.success = False
        self.error = error


class ReasoningTrace(BaseModel):
    """
    Complete audit trail for a single ORACLE pipeline run.

    Stores all agent steps, timing, and the final signal ID.
    Exportable to JSON or Markdown.
    """

    trace_id: str
    signal_id: Optional[str] = None
    asset: str
    timeframe: str
    started_at: datetime = Field(default_factory=_utcnow)
    ended_at: Optional[datetime] = None
    total_duration_ms: float = 0.0

    steps: list[TraceStep] = Field(default_factory=list)
    pipeline_success: bool = True
    error: Optional[str] = None

    def add_step(
        self,
        step_id: str,
        agent_name: str,
        step_name: str,
        inputs: Optional[dict[str, Any]] = None,
    ) -> TraceStep:
        """Create and append a new TraceStep, returning it for mutation."""
        step = TraceStep(
            step_id=step_id,
            agent_name=agent_name,
            step_name=step_name,
            started_at=_utcnow(),
            inputs=inputs or {},
        )
        self.steps.append(step)
        return step

    def finish(self, signal_id: Optional[str] = None) -> None:
        """Mark the trace as complete."""
        self.ended_at = _utcnow()
        self.total_duration_ms = (
            (self.ended_at - self.started_at).total_seconds() * 1000
        )
        if signal_id:
            self.signal_id = signal_id

    def fail(self, error: str) -> None:
        """Mark the trace as failed."""
        self.ended_at = _utcnow()
        self.total_duration_ms = (
            (self.ended_at - self.started_at).total_seconds() * 1000
        )
        self.pipeline_success = False
        self.error = error

    def to_json(self, indent: int = 2) -> str:
        """Serialize the trace to a JSON string."""
        return self.model_dump_json(indent=indent)

    def to_markdown(self) -> str:
        """Render the trace as a human-readable Markdown document."""
        lines: list[str] = []

        lines.append(f"# ORACLE Reasoning Trace")
        lines.append(f"")
        lines.append(f"| Field | Value |")
        lines.append(f"|---|---|")
        lines.append(f"| Trace ID | `{self.trace_id}` |")
        lines.append(f"| Signal ID | `{self.signal_id or 'N/A'}` |")
        lines.append(f"| Asset | {self.asset} |")
        lines.append(f"| Timeframe | {self.timeframe} |")
        lines.append(f"| Started | {self.started_at.isoformat()} |")
        lines.append(f"| Duration | {self.total_duration_ms:.0f}ms |")
        lines.append(f"| Status | {'✅ Success' if self.pipeline_success else '❌ Failed'} |")
        lines.append(f"")

        if self.error:
            lines.append(f"> **Error:** {self.error}")
            lines.append(f"")

        lines.append(f"## Agent Steps")
        lines.append(f"")

        for i, step in enumerate(self.steps, 1):
            status = "✅" if step.success else "❌"
            lines.append(f"### {i}. {status} {step.agent_name} — {step.step_name}")
            lines.append(f"")
            lines.append(f"- **Duration:** {step.duration_ms:.0f}ms")
            lines.append(f"- **Started:** {step.started_at.isoformat()}")
            if step.error:
                lines.append(f"- **Error:** {step.error}")
            lines.append(f"")

            if step.reasoning:
                lines.append(f"#### Reasoning")
                lines.append(f"")
                lines.append(step.reasoning)
                lines.append(f"")

            if step.summary:
                lines.append(f"#### Summary")
                lines.append(f"")
                lines.append(step.summary)
                lines.append(f"")

            if step.outputs:
                lines.append(f"#### Outputs")
                lines.append(f"")
                lines.append(f"```json")
                lines.append(json.dumps(step.outputs, indent=2, default=str))
                lines.append(f"```")
                lines.append(f"")

        return "\n".join(lines)

    def get_step(self, agent_name: str) -> Optional[TraceStep]:
        """Return the first step matching the given agent name."""
        for step in self.steps:
            if step.agent_name == agent_name:
                return step
        return None

    def agent_duration_ms(self, agent_name: str) -> float:
        """Return total duration for all steps of a given agent."""
        return sum(s.duration_ms for s in self.steps if s.agent_name == agent_name)


class ReasoningTraceStore:
    """
    Persists and retrieves ReasoningTrace objects via Redis.

    Traces are stored under the ``trace`` namespace with the signal TTL.
    """

    def __init__(self, cache: Optional[Cache] = None) -> None:
        self._cache = cache or Cache()

    async def save(self, trace: ReasoningTrace) -> bool:
        """Persist a trace to Redis keyed by trace_id."""
        from oracle.core.config import settings

        data = json.loads(trace.to_json())
        ok = await self._cache.set(
            "trace", trace.trace_id, data,
            ttl=settings.cache_ttl_signals * 24,  # keep traces longer than signals
        )
        # Also index by signal_id for easy lookup
        if trace.signal_id:
            await self._cache.set(
                "trace_by_signal", trace.signal_id, {"trace_id": trace.trace_id},
                ttl=settings.cache_ttl_signals * 24,
            )
        return ok

    async def get(self, trace_id: str) -> Optional[ReasoningTrace]:
        """Retrieve a trace by trace_id or signal_id."""
        # Try direct lookup first
        data = await self._cache.get("trace", trace_id)
        if data is None:
            # Try signal_id index
            ref = await self._cache.get("trace_by_signal", trace_id)
            if ref:
                data = await self._cache.get("trace", ref["trace_id"])
        if data is None:
            return None
        try:
            return ReasoningTrace.model_validate(data)
        except Exception as exc:
            logger.error("Failed to deserialize trace %s: %s", trace_id, exc)
            return None

    async def list_traces(self, limit: int = 50) -> list[str]:
        """Return a list of stored trace IDs."""
        keys = await self._cache.keys("trace")
        ids = [k.split(":")[-1] for k in keys if "trace_by_signal" not in k]
        return ids[:limit]

"""Tests for data models."""
import pytest
from datetime import datetime
from oracle.data.models import (
    MarketData, SentimentData, TradingSignal, SignalType, RiskLevel, ReasoningTrace
)


def test_market_data_creation():
    md = MarketData(asset="ETH", price_usd=3500.0, price_change_24h=2.5, volume_24h=1e10, market_cap=4e11)
    assert md.asset == "ETH"
    assert md.price_usd == 3500.0
    assert isinstance(md.timestamp, datetime)


def test_trading_signal_id_generated():
    sig = TradingSignal(asset="BTC", signal=SignalType.BUY, confidence=75.0, risk_level=RiskLevel.MEDIUM)
    assert sig.id.startswith("oracle-")
    assert len(sig.id) > 10


def test_reasoning_trace_markdown():
    trace = ReasoningTrace(asset="ETH")
    md = trace.to_markdown()
    assert "ORACLE Reasoning Trace" in md
    assert "ETH" in md


def test_sentiment_score_bounds():
    with pytest.raises(Exception):
        SentimentData(asset="ETH", score=1.5)  # exceeds max

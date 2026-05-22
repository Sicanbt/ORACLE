"""Tests for orchestrator pipeline."""
import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from oracle.core.orchestrator import OracleOrchestrator
from oracle.core.config import OracleConfig
from oracle.data.models import MarketData, SentimentData, AnalystReport, ValidationResult, SignalType, RiskLevel


@pytest.fixture
def config():
    return OracleConfig(mimo_api_key="test", anthropic_api_key="test", coingecko_api_key="test")


@pytest.fixture
def mock_market_data():
    return MarketData(asset="ETH", price_usd=3500.0, price_change_24h=2.5, volume_24h=1e10, market_cap=4e11)


@pytest.fixture
def mock_sentiment():
    return SentimentData(asset="ETH", score=0.3, news_headlines=["ETH hits new high"])


@pytest.mark.asyncio
async def test_orchestrator_full_pipeline(config, mock_market_data, mock_sentiment):
    orchestrator = OracleOrchestrator(config)

    mock_report = AnalystReport(
        asset="ETH", preliminary_signal=SignalType.BUY,
        preliminary_confidence=72.0, bullish_factors=["whale accumulation"],
        bearish_factors=["macro uncertainty"]
    )
    mock_validation = ValidationResult(
        original_signal=SignalType.BUY, original_confidence=72.0,
        adjusted_confidence=68.0, challenges=["recency bias possible"]
    )

    with patch.object(orchestrator.analyst, "analyze", new=AsyncMock(return_value=mock_report)),          patch.object(orchestrator.validator, "validate", new=AsyncMock(return_value=mock_validation)):

        from unittest.mock import patch as p
        with p("oracle.agents.collector.DataCollector.__aenter__", new=AsyncMock(return_value=MagicMock(
            collect=AsyncMock(return_value=(mock_market_data, mock_sentiment))
        ))), p("oracle.agents.collector.DataCollector.__aexit__", new=AsyncMock(return_value=None)):
            trace = await orchestrator.run("ETH")

    assert trace.final_signal is not None
    assert trace.final_signal.signal == SignalType.BUY
    assert trace.final_signal.confidence == 68.0
    assert trace.total_duration_ms > 0

"""Main orchestrator — coordinates the 4-agent pipeline."""
import asyncio
import logging
import time
from ..agents.collector import DataCollector
from ..agents.analyst import MarketAnalyst
from ..agents.validator import SignalValidator
from ..agents.signal_generator import SignalGenerator
from ..data.models import ReasoningTrace
from .config import OracleConfig

logger = logging.getLogger(__name__)


class OracleOrchestrator:
    """Coordinates Collector → Analyst → Validator → Generator pipeline."""

    def __init__(self, config: OracleConfig):
        self.config = config
        self.analyst = MarketAnalyst(api_key=config.mimo_api_key)
        self.validator = SignalValidator(api_key=config.anthropic_api_key)
        self.generator = SignalGenerator()

    async def run(self, asset: str) -> ReasoningTrace:
        trace = ReasoningTrace(asset=asset.upper())
        start = time.time()
        logger.info(f"[Orchestrator] Starting pipeline for {asset}")

        try:
            # Step 1: Collect
            async with DataCollector(api_key=self.config.coingecko_api_key) as collector:
                market_data, sentiment_data = await collector.collect(asset)
            trace.market_data = market_data
            trace.sentiment_data = sentiment_data

            # Step 2: Analyze
            analyst_report = await self.analyst.analyze(market_data, sentiment_data)
            trace.analyst_report = analyst_report

            # Step 3: Validate
            validation_result = await self.validator.validate(analyst_report)
            trace.validation_result = validation_result

            # Step 4: Generate signal
            signal = self.generator.generate(market_data, analyst_report, validation_result)
            signal.trace_id = trace.id
            trace.final_signal = signal

        except Exception as e:
            logger.error(f"[Orchestrator] Pipeline failed: {e}", exc_info=True)
            raise

        trace.total_duration_ms = int((time.time() - start) * 1000)
        logger.info(f"[Orchestrator] Pipeline complete in {trace.total_duration_ms}ms — {trace.final_signal.signal if trace.final_signal else 'NO SIGNAL'}")
        return trace

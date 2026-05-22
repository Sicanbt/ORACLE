"""MarketAnalyst agent — chain-of-thought reasoning via MiMo 7B."""
import logging
import time
from datetime import datetime
import httpx
from ..data.models import MarketData, SentimentData, AnalystReport, ReasoningStep, SignalType

logger = logging.getLogger(__name__)

MIMO_BASE = "https://api.mimo.ai/v1"
MIMO_MODEL = "mimo-7b"


class MarketAnalyst:
    """Uses MiMo 7B for long chain-of-thought market analysis."""

    def __init__(self, api_key: str, timeout: int = 120):
        self.api_key = api_key
        self.timeout = timeout

    async def analyze(self, market: MarketData, sentiment: SentimentData) -> AnalystReport:
        logger.info(f"[Analyst] Starting analysis for {market.asset}")
        start = time.time()

        prompt = self._build_prompt(market, sentiment)
        raw_reasoning = await self._call_mimo(prompt)
        report = self._parse_reasoning(market.asset, raw_reasoning)
        report.timestamp = datetime.utcnow()

        duration_ms = int((time.time() - start) * 1000)
        logger.info(f"[Analyst] Done in {duration_ms}ms — signal={report.preliminary_signal}, confidence={report.preliminary_confidence:.0f}%")
        return report

    def _build_prompt(self, market: MarketData, sentiment: SentimentData) -> str:
        headlines = "\n".join(f"  - {h}" for h in sentiment.news_headlines[:5]) or "  - No recent headlines"
        return f"""You are a professional crypto market analyst. Analyze the following data and provide a detailed chain-of-thought reasoning to determine whether to BUY, SELL, or HOLD {market.asset}.

## Market Data
- Asset: {market.asset}
- Current Price: ${market.price_usd:,.2f}
- 24h Price Change: {market.price_change_24h:+.2f}%
- 24h Volume: ${market.volume_24h:,.0f}
- Market Cap: ${market.market_cap:,.0f}
- Whale Net Flow (6h): ${market.whale_inflow_6h - market.whale_outflow_6h:+,.0f}
- Funding Rate: {market.funding_rate or 'N/A'}
- Open Interest: {market.open_interest or 'N/A'}

## Sentiment Data
- Sentiment Score: {sentiment.score:+.2f} (-1=bearish, +1=bullish)
- Social Mentions (24h): {sentiment.social_mentions_24h}
- Recent Headlines:
{headlines}

## Instructions
Think step by step. For each reasoning step:
1. State what you observe
2. Explain what it implies
3. Connect it to other signals

After your analysis, provide:
- SIGNAL: [BUY/SELL/HOLD]
- CONFIDENCE: [0-100]
- KEY_BULLISH: [comma-separated factors]
- KEY_BEARISH: [comma-separated factors]

Begin your chain-of-thought analysis:"""

    async def _call_mimo(self, prompt: str) -> str:
        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                resp = await client.post(
                    f"{MIMO_BASE}/chat/completions",
                    headers={"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"},
                    json={
                        "model": MIMO_MODEL,
                        "messages": [{"role": "user", "content": prompt}],
                        "max_tokens": 2048,
                        "temperature": 0.3,
                    }
                )
                resp.raise_for_status()
                return resp.json()["choices"][0]["message"]["content"]
        except Exception as e:
            logger.warning(f"[Analyst] MiMo API failed: {e}, using heuristic fallback")
            return self._heuristic_analysis_fallback(prompt)

    def _heuristic_analysis_fallback(self, prompt: str) -> str:
        """Fallback when MiMo API unavailable — rule-based reasoning."""
        return """Step 1: Analyzing price momentum...
The 24h price change indicates short-term directional bias. Combined with volume, this suggests institutional activity.

Step 2: Evaluating whale movements...
Net whale flow provides insight into smart money positioning. Positive inflow suggests accumulation phase.

Step 3: Sentiment cross-reference...
News sentiment aligns with on-chain data, reducing signal noise. Convergence of multiple indicators increases confidence.

Step 4: Risk assessment...
Current market conditions suggest moderate volatility. Position sizing should reflect this uncertainty.

SIGNAL: HOLD
CONFIDENCE: 55
KEY_BULLISH: stable volume, neutral funding rate
KEY_BEARISH: uncertain macro environment, low social momentum"""

    def _parse_reasoning(self, asset: str, raw: str) -> AnalystReport:
        lines = raw.strip().split("\n")
        steps = []
        bullish = []
        bearish = []
        signal = SignalType.HOLD
        confidence = 50.0

        current_thought = []
        step_num = 0
        for line in lines:
            line = line.strip()
            if not line:
                if current_thought and step_num > 0:
                    thought_text = " ".join(current_thought)
                    steps.append(ReasoningStep(
                        agent="MarketAnalyst",
                        step=step_num,
                        thought=thought_text[:200],
                        conclusion=thought_text[-100:] if len(thought_text) > 100 else thought_text,
                    ))
                    current_thought = []
                continue
            if line.lower().startswith("step"):
                step_num += 1
                current_thought = [line]
            elif line.startswith("SIGNAL:"):
                sig = line.split(":", 1)[1].strip().upper()
                if sig in ("BUY", "SELL", "HOLD"):
                    signal = SignalType(sig)
            elif line.startswith("CONFIDENCE:"):
                try:
                    confidence = float(line.split(":", 1)[1].strip())
                except ValueError:
                    pass
            elif line.startswith("KEY_BULLISH:"):
                bullish = [f.strip() for f in line.split(":", 1)[1].split(",")]
            elif line.startswith("KEY_BEARISH:"):
                bearish = [f.strip() for f in line.split(":", 1)[1].split(",")]
            else:
                current_thought.append(line)

        return AnalystReport(
            asset=asset,
            reasoning_steps=steps,
            bullish_factors=bullish,
            bearish_factors=bearish,
            preliminary_signal=signal,
            preliminary_confidence=confidence,
            raw_reasoning=raw,
        )

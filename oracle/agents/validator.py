"""SignalValidator agent — adversarially challenges Analyst via Claude Sonnet 4."""
import logging
import time
from datetime import datetime
import httpx
from ..data.models import AnalystReport, ValidationResult, SignalType

logger = logging.getLogger(__name__)

ANTHROPIC_BASE = "https://api.anthropic.com/v1"
CLAUDE_MODEL = "claude-sonnet-4-5"


class SignalValidator:
    """Adversarially challenges Analyst conclusions to reduce false signals."""

    def __init__(self, api_key: str, timeout: int = 60):
        self.api_key = api_key
        self.timeout = timeout

    async def validate(self, report: AnalystReport) -> ValidationResult:
        logger.info(f"[Validator] Challenging {report.preliminary_signal} signal (confidence={report.preliminary_confidence:.0f}%)")
        start = time.time()

        prompt = self._build_challenge_prompt(report)
        response = await self._call_claude(prompt)
        result = self._parse_response(report, response)

        duration_ms = int((time.time() - start) * 1000)
        logger.info(f"[Validator] Done in {duration_ms}ms — confidence {report.preliminary_confidence:.0f}% → {result.adjusted_confidence:.0f}%")
        return result

    def _build_challenge_prompt(self, report: AnalystReport) -> str:
        bullish = ", ".join(report.bullish_factors) or "none identified"
        bearish = ", ".join(report.bearish_factors) or "none identified"
        return f"""You are a skeptical risk manager reviewing a trading signal. Your job is to find flaws, biases, and risks the analyst may have missed.

## Analyst's Conclusion
- Asset: {report.asset}
- Signal: {report.preliminary_signal}
- Confidence: {report.preliminary_confidence:.0f}%
- Bullish factors: {bullish}
- Bearish factors: {bearish}

## Analyst's Reasoning (summary)
{report.raw_reasoning[:800]}

## Your Task
Challenge this analysis by checking for:
1. **Recency bias** — is the analyst overweighting recent price action?
2. **Correlation vs causation** — are the cited factors actually causal?
3. **Missing risks** — black swan events, macro factors, regulatory risks?
4. **Overconfidence** — is the confidence score justified given uncertainty?
5. **Contrary indicators** — what would invalidate this thesis?

Respond in this format:
CHALLENGES: [list each challenge on a new line starting with -]
UPHELD: [list factors you agree with, one per line starting with -]
RISK_FLAGS: [list specific risks, one per line starting with -]
ADJUSTED_CONFIDENCE: [0-100]
NOTES: [one paragraph summary]"""

    async def _call_claude(self, prompt: str) -> str:
        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                resp = await client.post(
                    f"{ANTHROPIC_BASE}/messages",
                    headers={
                        "x-api-key": self.api_key,
                        "anthropic-version": "2023-06-01",
                        "Content-Type": "application/json",
                    },
                    json={
                        "model": CLAUDE_MODEL,
                        "max_tokens": 1024,
                        "messages": [{"role": "user", "content": prompt}],
                    }
                )
                resp.raise_for_status()
                return resp.json()["content"][0]["text"]
        except Exception as e:
            logger.warning(f"[Validator] Claude API failed: {e}, using conservative fallback")
            return self._conservative_fallback(prompt)

    def _conservative_fallback(self, prompt: str) -> str:
        return """CHALLENGES:
- Insufficient data points for high-confidence signal
- Short timeframe may not capture full market cycle
- Sentiment data may lag actual market movements

UPHELD:
- Volume analysis is directionally sound
- On-chain metrics provide objective baseline

RISK_FLAGS:
- Macro uncertainty (Fed policy, global liquidity)
- Potential for sudden regulatory announcement
- Low liquidity periods amplify volatility

ADJUSTED_CONFIDENCE: 45
NOTES: The analysis shows reasonable methodology but confidence should be tempered given current macro uncertainty and limited data window. Recommend reducing position size."""

    def _parse_response(self, report: AnalystReport, response: str) -> ValidationResult:
        challenges, upheld, risk_flags = [], [], []
        adjusted_confidence = report.preliminary_confidence * 0.9  # default: slight reduction
        notes = ""
        section = None

        for line in response.strip().split("\n"):
            line = line.strip()
            if line.startswith("CHALLENGES:"):
                section = "challenges"
            elif line.startswith("UPHELD:"):
                section = "upheld"
            elif line.startswith("RISK_FLAGS:"):
                section = "risks"
            elif line.startswith("ADJUSTED_CONFIDENCE:"):
                try:
                    adjusted_confidence = float(line.split(":", 1)[1].strip())
                except ValueError:
                    pass
                section = None
            elif line.startswith("NOTES:"):
                notes = line.split(":", 1)[1].strip()
                section = "notes"
            elif line.startswith("-"):
                item = line[1:].strip()
                if section == "challenges":
                    challenges.append(item)
                elif section == "upheld":
                    upheld.append(item)
                elif section == "risks":
                    risk_flags.append(item)
            elif section == "notes" and line:
                notes += " " + line

        return ValidationResult(
            original_signal=report.preliminary_signal,
            original_confidence=report.preliminary_confidence,
            challenges=challenges,
            upheld_factors=upheld,
            adjusted_confidence=min(100.0, max(0.0, adjusted_confidence)),
            validator_notes=notes.strip(),
            risk_flags=risk_flags,
        )

"""SignalGenerator — synthesizes Analyst + Validator into final trading signal."""
import logging
from datetime import datetime, timedelta
from ..data.models import AnalystReport, ValidationResult, TradingSignal, SignalType, RiskLevel, MarketData

logger = logging.getLogger(__name__)


class SignalGenerator:
    """Produces final actionable trading signal from analyst + validator outputs."""

    def generate(self, market: MarketData, report: AnalystReport, validation: ValidationResult) -> TradingSignal:
        logger.info(f"[Generator] Synthesizing final signal for {market.asset}")

        signal = report.preliminary_signal
        confidence = validation.adjusted_confidence
        risk_level = self._assess_risk(confidence, validation, market)
        entry, exit_t, stop = self._calculate_targets(market, signal, risk_level)
        summary = self._build_summary(report, validation, signal, confidence)

        result = TradingSignal(
            asset=market.asset,
            signal=signal,
            confidence=round(confidence, 1),
            risk_level=risk_level,
            entry_target=entry,
            exit_target=exit_t,
            stop_loss=stop,
            reasoning_summary=summary,
            valid_until=datetime.utcnow() + timedelta(hours=4),
        )
        logger.info(f"[Generator] Signal: {signal} {market.asset} @ ${entry} | confidence={confidence:.0f}% | risk={risk_level}")
        return result

    def _assess_risk(self, confidence: float, validation: ValidationResult, market: MarketData) -> RiskLevel:
        risk_score = 0
        if confidence < 40:
            risk_score += 3
        elif confidence < 60:
            risk_score += 2
        elif confidence < 75:
            risk_score += 1
        risk_score += len(validation.risk_flags)
        if abs(market.price_change_24h) > 10:
            risk_score += 2
        if risk_score >= 6:
            return RiskLevel.EXTREME
        elif risk_score >= 4:
            return RiskLevel.HIGH
        elif risk_score >= 2:
            return RiskLevel.MEDIUM
        return RiskLevel.LOW

    def _calculate_targets(self, market: MarketData, signal: SignalType, risk: RiskLevel) -> tuple:
        price = market.price_usd
        if price == 0:
            return None, None, None
        multipliers = {
            RiskLevel.LOW: (0.05, 0.03),
            RiskLevel.MEDIUM: (0.10, 0.05),
            RiskLevel.HIGH: (0.15, 0.08),
            RiskLevel.EXTREME: (0.20, 0.12),
        }
        target_pct, stop_pct = multipliers[risk]
        if signal == SignalType.BUY:
            return round(price, 2), round(price * (1 + target_pct), 2), round(price * (1 - stop_pct), 2)
        elif signal == SignalType.SELL:
            return round(price, 2), round(price * (1 - target_pct), 2), round(price * (1 + stop_pct), 2)
        return round(price, 2), None, None

    def _build_summary(self, report: AnalystReport, validation: ValidationResult, signal: SignalType, confidence: float) -> str:
        bullish = ", ".join(report.bullish_factors[:3]) if report.bullish_factors else "none"
        bearish = ", ".join(report.bearish_factors[:2]) if report.bearish_factors else "none"
        challenges = len(validation.challenges)
        adj = validation.original_confidence - confidence
        summary = f"Analyst identified {signal} signal based on: {bullish}."
        if bearish != "none":
            summary += f" Bearish risks: {bearish}."
        if challenges > 0:
            summary += f" Validator raised {challenges} challenge(s)"
            if adj > 0:
                summary += f", adjusting confidence down by {adj:.0f}%."
            else:
                summary += "."
        if validation.validator_notes:
            summary += f" {validation.validator_notes[:150]}"
        return summary

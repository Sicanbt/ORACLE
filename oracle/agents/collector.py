"""DataCollector agent — fetches on-chain, news, and sentiment data."""
import asyncio
import logging
from datetime import datetime
from typing import Optional
import httpx
from ..data.models import MarketData, SentimentData

logger = logging.getLogger(__name__)

COINGECKO_BASE = "https://api.coingecko.com/api/v3"
DEFILLAMA_BASE = "https://api.llama.fi"

ASSET_IDS = {
    "BTC": "bitcoin", "ETH": "ethereum", "SOL": "solana",
    "BNB": "binancecoin", "ARB": "arbitrum", "OP": "optimism",
}

NEWS_FEEDS = [
    "https://cointelegraph.com/rss",
    "https://decrypt.co/feed",
    "https://thedefiant.io/feed",
]


class DataCollector:
    """Fetches and normalizes market data from multiple sources."""

    def __init__(self, api_key: Optional[str] = None, timeout: int = 15):
        self.api_key = api_key
        self.timeout = timeout
        self._client: Optional[httpx.AsyncClient] = None

    async def __aenter__(self):
        headers = {}
        if self.api_key:
            headers["x-cg-pro-api-key"] = self.api_key
        self._client = httpx.AsyncClient(headers=headers, timeout=self.timeout)
        return self

    async def __aexit__(self, *args):
        if self._client:
            await self._client.aclose()

    async def collect(self, asset: str) -> tuple[MarketData, SentimentData]:
        """Run all collectors in parallel and return fused data."""
        logger.info(f"[Collector] Starting data collection for {asset}")
        market_task = asyncio.create_task(self._fetch_market_data(asset))
        sentiment_task = asyncio.create_task(self._fetch_sentiment(asset))
        market_data, sentiment_data = await asyncio.gather(market_task, sentiment_task)
        logger.info(f"[Collector] Done — price=${market_data.price_usd:.2f}, sentiment={sentiment_data.score:.2f}")
        return market_data, sentiment_data

    async def _fetch_market_data(self, asset: str) -> MarketData:
        coin_id = ASSET_IDS.get(asset.upper(), asset.lower())
        try:
            resp = await self._client.get(
                f"{COINGECKO_BASE}/coins/{coin_id}",
                params={"localization": "false", "tickers": "false", "community_data": "true", "developer_data": "false"}
            )
            resp.raise_for_status()
            d = resp.json()
            md = d["market_data"]
            return MarketData(
                asset=asset.upper(),
                price_usd=md["current_price"]["usd"],
                price_change_24h=md["price_change_percentage_24h"] or 0.0,
                volume_24h=md["total_volume"]["usd"],
                market_cap=md["market_cap"]["usd"],
                whale_inflow_6h=0.0,
                whale_outflow_6h=0.0,
            )
        except Exception as e:
            logger.warning(f"[Collector] CoinGecko failed: {e}, using fallback")
            return MarketData(asset=asset.upper(), price_usd=0, price_change_24h=0, volume_24h=0, market_cap=0)

    async def _fetch_sentiment(self, asset: str) -> SentimentData:
        """Fetch news headlines and compute basic sentiment score."""
        headlines = []
        score = 0.0
        positive_words = {"bullish", "surge", "rally", "breakout", "adoption", "upgrade", "partnership", "launch", "growth", "record"}
        negative_words = {"bearish", "crash", "dump", "hack", "exploit", "ban", "regulation", "lawsuit", "fear", "sell-off"}
        try:
            for feed_url in NEWS_FEEDS[:2]:
                try:
                    resp = await self._client.get(feed_url, timeout=8)
                    text = resp.text.lower()
                    asset_lower = asset.lower()
                    import re
                    items = re.findall(r"<title>(.*?)</title>", text)
                    relevant = [i for i in items if asset_lower in i.lower() or "crypto" in i.lower() or "defi" in i.lower()][:5]
                    headlines.extend(relevant)
                except Exception:
                    pass
            for h in headlines:
                h_lower = h.lower()
                pos = sum(1 for w in positive_words if w in h_lower)
                neg = sum(1 for w in negative_words if w in h_lower)
                score += (pos - neg) * 0.1
            score = max(-1.0, min(1.0, score))
        except Exception as e:
            logger.warning(f"[Collector] Sentiment fetch failed: {e}")
        return SentimentData(asset=asset.upper(), score=score, news_headlines=headlines[:10], social_mentions_24h=0)

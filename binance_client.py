"""
Binance Futures public data client.
No API key required for these endpoints.
"""
from __future__ import annotations

import time
from typing import Any, Dict, List, Optional

import httpx

BASE = "https://fapi.binance.com"
DATA = "https://fapi.binance.com/futures/data"


class BinanceClient:
    def __init__(self, timeout: float = 12.0):
        self.client = httpx.AsyncClient(timeout=timeout)

    async def close(self):
        await self.client.aclose()

    async def _get(self, url: str, params: Optional[Dict] = None) -> Any:
        r = await self.client.get(url, params=params)
        r.raise_for_status()
        return r.json()

    # ---------- market data ----------

    async def get_24h_tickers(self) -> List[Dict]:
        """All USDT-M perpetual 24h tickers."""
        data = await self._get(f"{BASE}/fapi/v1/ticker/24hr")
        # filter only perpetual-like (most USDT pairs on fapi are perps)
        return [t for t in data if t["symbol"].endswith("USDT")]

    async def get_ticker(self, symbol: str) -> Optional[Dict]:
        data = await self._get(f"{BASE}/fapi/v1/ticker/24hr", {"symbol": symbol.upper()})
        return data

    async def get_open_interest(self, symbol: str) -> Optional[Dict]:
        """Current open interest (contracts + time)."""
        try:
            return await self._get(f"{BASE}/fapi/v1/openInterest", {"symbol": symbol.upper()})
        except Exception:
            return None

    async def get_open_interest_hist(
        self, symbol: str, period: str = "5m", limit: int = 30
    ) -> List[Dict]:
        """
        Historical OI.
        period: 5m, 15m, 30m, 1h, 2h, 4h, 6h, 12h, 1d
        max limit 500, only last ~30 days available.
        """
        try:
            return await self._get(
                f"{DATA}/openInterestHist",
                {"symbol": symbol.upper(), "period": period, "limit": limit},
            )
        except Exception:
            return []

    async def get_taker_long_short_ratio(
        self, symbol: str, period: str = "5m", limit: int = 30
    ) -> List[Dict]:
        """
        Taker buy/sell volume ratio.
        Useful as CVD proxy: high buyVol / sellVol = aggressive buying.
        """
        try:
            return await self._get(
                f"{DATA}/takerlongshortRatio",
                {"symbol": symbol.upper(), "period": period, "limit": limit},
            )
        except Exception:
            return []

    async def get_funding_rate(self, symbol: str) -> Optional[Dict]:
        try:
            data = await self._get(
                f"{BASE}/fapi/v1/premiumIndex", {"symbol": symbol.upper()}
            )
            return data
        except Exception:
            return None

    async def get_klines(
        self, symbol: str, interval: str = "1h", limit: int = 48
    ) -> List[List]:
        try:
            return await self._get(
                f"{BASE}/fapi/v1/klines",
                {"symbol": symbol.upper(), "interval": interval, "limit": limit},
            )
        except Exception:
            return []


# ---------- helpers ----------

def calc_oi_change_pct(hist: List[Dict]) -> Optional[float]:
    """% change of open interest (in contracts) from oldest to newest point."""
    if not hist or len(hist) < 2:
        return None
    try:
        first = float(hist[0]["sumOpenInterest"])
        last = float(hist[-1]["sumOpenInterest"])
        if first == 0:
            return None
        return ((last - first) / first) * 100.0
    except (KeyError, ValueError, TypeError):
        return None


def calc_taker_bias(hist: List[Dict]) -> Optional[float]:
    """
    Average buy/sell ratio over the window.
    > 1.0 = more aggressive buying, < 1.0 = more aggressive selling.
    """
    if not hist:
        return None
    ratios = []
    for row in hist:
        try:
            buy = float(row.get("buyVol", 0) or 0)
            sell = float(row.get("sellVol", 0) or 0)
            if sell > 0:
                ratios.append(buy / sell)
        except (ValueError, TypeError):
            continue
    if not ratios:
        return None
    return sum(ratios) / len(ratios)

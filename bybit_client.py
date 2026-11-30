"""
Bybit public linear perpetual data (no API key needed for these endpoints).
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

import httpx

BASE = "https://api.bybit.com"


class BybitClient:
    def __init__(self, timeout: float = 12.0):
        self.client = httpx.AsyncClient(timeout=timeout)

    async def close(self):
        await self.client.aclose()

    async def _get(self, path: str, params: Optional[Dict] = None) -> Any:
        r = await self.client.get(f"{BASE}{path}", params=params)
        r.raise_for_status()
        data = r.json()
        if data.get("retCode") != 0:
            raise RuntimeError(f"Bybit error: {data.get('retMsg')}")
        return data.get("result", {})

    async def get_tickers(self, category: str = "linear") -> List[Dict]:
        """All linear (USDT) perpetual tickers."""
        result = await self._get("/v5/market/tickers", {"category": category})
        return result.get("list", [])

    async def get_ticker(self, symbol: str) -> Optional[Dict]:
        result = await self._get(
            "/v5/market/tickers",
            {"category": "linear", "symbol": symbol.upper()},
        )
        lst = result.get("list", [])
        return lst[0] if lst else None

    async def get_open_interest(
        self, symbol: str, interval: str = "5min", limit: int = 50
    ) -> List[Dict]:
        """
        OI history.
        intervalTime: 5min, 15min, 30min, 1h, 4h, 1d
        """
        result = await self._get(
            "/v5/market/open-interest",
            {
                "category": "linear",
                "symbol": symbol.upper(),
                "intervalTime": interval,
                "limit": limit,
            },
        )
        return result.get("list", [])

    async def get_funding_rate(self, symbol: str) -> Optional[Dict]:
        result = await self._get(
            "/v5/market/tickers",
            {"category": "linear", "symbol": symbol.upper()},
        )
        lst = result.get("list", [])
        return lst[0] if lst else None


def calc_bybit_oi_change_pct(hist: List[Dict]) -> Optional[float]:
    """Bybit returns newest first. Convert to oldest→newest change."""
    if not hist or len(hist) < 2:
        return None
    try:
        # list is usually newest first
        newest = float(hist[0]["openInterest"])
        oldest = float(hist[-1]["openInterest"])
        if oldest == 0:
            return None
        return ((newest - oldest) / oldest) * 100.0
    except (KeyError, ValueError, TypeError, IndexError):
        return None

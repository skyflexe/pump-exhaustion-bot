"""
Core logic: scan for pumps + check exhaustion signals (Binance + Bybit).
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

from binance_client import (
    BinanceClient,
    calc_oi_change_pct,
    calc_taker_bias,
)
from bybit_client import BybitClient, calc_bybit_oi_change_pct
from config import settings
from storage import add_to_watchlist, list_watchlist, update_symbol_state

logger = logging.getLogger(__name__)


@dataclass
class ExhaustionSignal:
    symbol: str
    price: float
    change_24h: float
    oi_change_pct: float
    taker_bias: Optional[float]
    funding_rate: Optional[float]
    volume_24h: float
    reason: str
    exchange: str = "binance"


async def scan_pumps_binance(client: BinanceClient) -> List[Tuple[str, float, float]]:
    tickers = await client.get_24h_tickers()
    results = []
    for t in tickers:
        try:
            change = float(t.get("priceChangePercent", 0))
            vol = float(t.get("quoteVolume", 0))
            if change >= settings.pump_threshold_24h and vol >= settings.min_volume_usdt:
                results.append((t["symbol"], change, vol))
        except (ValueError, TypeError, KeyError):
            continue
    results.sort(key=lambda x: x[1], reverse=True)
    return results[:40]


async def scan_pumps_bybit(client: BybitClient) -> List[Tuple[str, float, float]]:
    tickers = await client.get_tickers()
    results = []
    for t in tickers:
        try:
            symbol = t.get("symbol", "")
            if not symbol.endswith("USDT"):
                continue
            change = float(t.get("price24hPcnt", 0)) * 100  # Bybit gives fraction
            vol = float(t.get("turnover24h", 0))
            if change >= settings.pump_threshold_24h and vol >= settings.min_volume_usdt:
                results.append((symbol, change, vol))
        except (ValueError, TypeError, KeyError):
            continue
    results.sort(key=lambda x: x[1], reverse=True)
    return results[:40]


async def scan_pumps(
    binance: BinanceClient, bybit: BybitClient
) -> List[Tuple[str, float, float, str]]:
    """
    Combined scan. Returns (symbol, change, volume, preferred_exchange).
    Prefer Binance if present on both.
    """
    b_list = await scan_pumps_binance(binance)
    y_list = await scan_pumps_bybit(bybit)

    merged: Dict[str, Tuple[float, float, str]] = {}
    for sym, chg, vol in y_list:
        merged[sym] = (chg, vol, "bybit")
    for sym, chg, vol in b_list:
        merged[sym] = (chg, vol, "binance")  # overwrite → prefer binance

    out = [(s, v[0], v[1], v[2]) for s, v in merged.items()]
    out.sort(key=lambda x: x[1], reverse=True)
    return out[:30]


async def auto_add_pumps(binance: BinanceClient, bybit: BybitClient) -> List[str]:
    pumps = await scan_pumps(binance, bybit)
    wl = list_watchlist()
    added = []
    for symbol, change, vol, _ex in pumps:
        if symbol not in wl:
            add_to_watchlist(symbol, source="scanner", pump_pct=change)
            added.append(symbol)
            logger.info(f"Auto-added: {symbol} +{change:.1f}%")
    return added


async def check_symbol_binance(
    client: BinanceClient, symbol: str
) -> Optional[ExhaustionSignal]:
    symbol = symbol.upper()
    ticker = await client.get_ticker(symbol)
    if not ticker:
        return None
    try:
        price = float(ticker["lastPrice"])
        change_24h = float(ticker["priceChangePercent"])
        volume_24h = float(ticker["quoteVolume"])
    except (KeyError, ValueError):
        return None

    oi_hist = await client.get_open_interest_hist(symbol, period="5m", limit=30)
    oi_change = calc_oi_change_pct(oi_hist)

    taker_hist = await client.get_taker_long_short_ratio(symbol, period="5m", limit=12)
    bias = calc_taker_bias(taker_hist)

    funding_data = await client.get_funding_rate(symbol)
    funding = None
    if funding_data:
        try:
            funding = float(funding_data.get("lastFundingRate", 0)) * 100
        except (ValueError, TypeError):
            pass

    oi_now = await client.get_open_interest(symbol)
    current_oi = float(oi_now["openInterest"]) if oi_now else 0.0
    update_symbol_state(symbol, current_oi, price, {"change_24h": change_24h, "ex": "binance"})

    if oi_change is None or oi_change > -settings.oi_drop_threshold_pct:
        return None

    reasons = [f"OI ↓ {oi_change:.1f}%"]
    if bias is not None and bias < 0.95:
        reasons.append(f"Taker {bias:.2f}")

    return ExhaustionSignal(
        symbol=symbol,
        price=price,
        change_24h=change_24h,
        oi_change_pct=oi_change,
        taker_bias=bias,
        funding_rate=funding,
        volume_24h=volume_24h,
        reason=" | ".join(reasons),
        exchange="binance",
    )


async def check_symbol_bybit(
    client: BybitClient, symbol: str
) -> Optional[ExhaustionSignal]:
    symbol = symbol.upper()
    ticker = await client.get_ticker(symbol)
    if not ticker:
        return None
    try:
        price = float(ticker["lastPrice"])
        change_24h = float(ticker.get("price24hPcnt", 0)) * 100
        volume_24h = float(ticker.get("turnover24h", 0))
        funding = float(ticker.get("fundingRate", 0)) * 100
    except (KeyError, ValueError, TypeError):
        return None

    oi_hist = await client.get_open_interest(symbol, interval="5min", limit=30)
    oi_change = calc_bybit_oi_change_pct(oi_hist)

    if oi_hist:
        try:
            current_oi = float(oi_hist[0]["openInterest"])
            update_symbol_state(symbol, current_oi, price, {"change_24h": change_24h, "ex": "bybit"})
        except Exception:
            pass

    if oi_change is None or oi_change > -settings.oi_drop_threshold_pct:
        return None

    reasons = [f"OI ↓ {oi_change:.1f}% (Bybit)"]
    return ExhaustionSignal(
        symbol=symbol,
        price=price,
        change_24h=change_24h,
        oi_change_pct=oi_change,
        taker_bias=None,
        funding_rate=funding,
        volume_24h=volume_24h,
        reason=" | ".join(reasons),
        exchange="bybit",
    )


async def check_symbol(
    binance: BinanceClient, bybit: BybitClient, symbol: str
) -> Optional[ExhaustionSignal]:
    """Try Binance first, fallback to Bybit."""
    try:
        sig = await check_symbol_binance(binance, symbol)
        if sig:
            return sig
    except Exception as e:
        logger.debug(f"Binance check {symbol}: {e}")

    try:
        return await check_symbol_bybit(bybit, symbol)
    except Exception as e:
        logger.warning(f"Bybit check {symbol}: {e}")
        return None


async def check_all_watched(
    binance: BinanceClient, bybit: BybitClient
) -> List[ExhaustionSignal]:
    wl = list_watchlist()
    signals = []
    for symbol in list(wl.keys()):
        try:
            sig = await check_symbol(binance, bybit, symbol)
            if sig:
                signals.append(sig)
        except Exception as e:
            logger.warning(f"Error checking {symbol}: {e}")
    return signals


def format_signal(sig: ExhaustionSignal) -> str:
    bias_str = f"{sig.taker_bias:.2f}" if sig.taker_bias is not None else "n/a"
    funding_str = f"{sig.funding_rate:.3f}%" if sig.funding_rate is not None else "n/a"
    return (
        f"🚨 <b>Топливо кончилось</b>\n\n"
        f"<b>{sig.symbol}</b>  ({sig.exchange})\n"
        f"Цена: <code>{sig.price}</code> ({sig.change_24h:+.1f}% 24h)\n"
        f"OI change: <b>{sig.oi_change_pct:.1f}%</b>\n"
        f"Taker bias: {bias_str}\n"
        f"Funding: {funding_str}\n"
        f"Volume 24h: {sig.volume_24h:,.0f} USDT\n\n"
        f"📌 {sig.reason}\n\n"
        f"Можно рассматривать шорт / фиксацию лонга."
    )

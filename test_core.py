"""
Быстрый тест ядра без Telegram.
Запуск: python test_core.py
"""
import asyncio
import logging

from binance_client import BinanceClient, calc_oi_change_pct, calc_taker_bias
from bybit_client import BybitClient
from monitor import scan_pumps, check_symbol

logging.basicConfig(level=logging.INFO)


async def main():
    binance = BinanceClient()
    bybit = BybitClient()
    try:
        print("=== 1. Top pumps (24h) Binance + Bybit ===")
        pumps = await scan_pumps(binance, bybit)
        for item in pumps[:10]:
            sym, chg, vol, ex = item
            print(f"  {sym:12} +{chg:6.1f}%   vol {vol/1e6:7.1f}M  ({ex})")

        if not pumps:
            print("  No strong pumps found with current filters.")
            test_symbols = ["BTCUSDT", "ETHUSDT"]
        else:
            test_symbols = [p[0] for p in pumps[:3]]

        print("\n=== 2. Check exhaustion metrics ===")
        for sym in test_symbols:
            print(f"\n--- {sym} ---")
            oi_hist = await binance.get_open_interest_hist(sym, period="5m", limit=30)
            oi_chg = calc_oi_change_pct(oi_hist)
            print(f"  Binance OI points: {len(oi_hist)}, change: {oi_chg}")

            taker = await binance.get_taker_long_short_ratio(sym, period="5m", limit=12)
            bias = calc_taker_bias(taker)
            print(f"  Taker points: {len(taker)}, bias: {bias}")

            sig = await check_symbol(binance, bybit, sym)
            if sig:
                print(f"  SIGNAL: {sig.reason}")
            else:
                print("  No exhaustion signal right now")

    finally:
        await binance.close()
        await bybit.close()


if __name__ == "__main__":
    asyncio.run(main())

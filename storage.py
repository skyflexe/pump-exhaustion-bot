"""
Simple JSON storage for watchlist and last known metrics.
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from config import settings


def _ensure_dir(path: str):
    Path(path).parent.mkdir(parents=True, exist_ok=True)


def load_json(path: str, default: Any) -> Any:
    if not os.path.exists(path):
        return default
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def save_json(path: str, data: Any):
    _ensure_dir(path)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)


# ---------- watchlist ----------

def load_watchlist() -> Dict[str, Dict]:
    """
    {
      "EVAAUSDT": {
        "added_at": "...",
        "source": "manual" | "scanner",
        "pump_pct_24h": 120.5,
        "last_alert_at": null
      }
    }
    """
    return load_json(settings.watchlist_file, {})


def save_watchlist(data: Dict[str, Dict]):
    save_json(settings.watchlist_file, data)


def add_to_watchlist(symbol: str, source: str = "manual", pump_pct: float = 0.0):
    wl = load_watchlist()
    symbol = symbol.upper()
    if not symbol.endswith("USDT"):
        symbol = symbol + "USDT"
    wl[symbol] = {
        "added_at": datetime.now(timezone.utc).isoformat(),
        "source": source,
        "pump_pct_24h": pump_pct,
        "last_alert_at": None,
    }
    save_watchlist(wl)
    return symbol


def remove_from_watchlist(symbol: str) -> bool:
    wl = load_watchlist()
    symbol = symbol.upper()
    if not symbol.endswith("USDT"):
        symbol = symbol + "USDT"
    if symbol in wl:
        del wl[symbol]
        save_watchlist(wl)
        return True
    return False


def list_watchlist() -> Dict[str, Dict]:
    return load_watchlist()


# ---------- state (last metrics for comparison) ----------

def load_state() -> Dict[str, Dict]:
    """
    {
      "EVAAUSDT": {
        "oi": 12345.0,
        "price": 12.5,
        "ts": "..."
      }
    }
    """
    return load_json(settings.state_file, {})


def save_state(data: Dict[str, Dict]):
    save_json(settings.state_file, data)


def update_symbol_state(symbol: str, oi: float, price: float, extra: Optional[Dict] = None):
    st = load_state()
    entry = {
        "oi": oi,
        "price": price,
        "ts": datetime.now(timezone.utc).isoformat(),
    }
    if extra:
        entry.update(extra)
    st[symbol.upper()] = entry
    save_state(st)

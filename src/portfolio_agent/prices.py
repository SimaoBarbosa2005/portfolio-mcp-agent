"""Market prices and FX. Yahoo Finance when online, the workbook's Prices sheet as fallback.

Results are cached on disk (.cache/) so repeated questions do not hit the network.
"""
from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Protocol

from .models import Portfolio, Price

CACHE_DIR = Path(".cache")
LATEST_TTL_S = 15 * 60
HISTORY_TTL_S = 24 * 60 * 60
FX_SYMBOLS = {"USD": "EURUSD=X", "GBP": "EURGBP=X", "CHF": "EURCHF=X"}  # quoted as <ccy> per 1 EUR


class PriceSource(Protocol):
    name: str

    def latest(self, symbol: str) -> tuple[float, str]:
        """(price, currency)"""

    def monthly_history(self, symbol: str, start: date) -> list[tuple[date, float]]:
        """Month-start dates with adjusted close (dividends reinvested)."""


class YahooSource:
    name = "yahoo"

    def latest(self, symbol: str) -> tuple[float, str]:
        import yfinance as yf
        info = yf.Ticker(symbol).fast_info
        price = info["last_price"]
        if price is None or price != price:  # None or NaN
            raise LookupError(f"Yahoo has no price for {symbol}")
        return float(price), str(info["currency"]).upper()

    def monthly_history(self, symbol: str, start: date) -> list[tuple[date, float]]:
        import yfinance as yf
        h = yf.Ticker(symbol).history(start=start.isoformat(), interval="1mo", auto_adjust=True)
        if h.empty:
            raise LookupError(f"Yahoo has no history for {symbol}")
        return [(ts.date(), float(c)) for ts, c in h["Close"].dropna().items()]


@dataclass
class _DiskCache:
    path: Path

    def get(self, key: str, ttl: float):
        data = self._load()
        hit = data.get(key)
        return hit["value"] if hit and time.time() - hit["at"] < ttl else None

    def put(self, key: str, value) -> None:
        data = self._load()
        data[key] = {"at": time.time(), "value": value}
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(data), encoding="utf-8")

    def _load(self) -> dict:
        try:
            return json.loads(self.path.read_text(encoding="utf-8"))
        except (FileNotFoundError, json.JSONDecodeError):
            return {}


@dataclass
class Quotes:
    prices: dict[str, Price]
    fx: dict[str, float]                       # currency -> EUR per 1 unit
    sources: dict[str, str] = field(default_factory=dict)  # ticker/currency -> "yahoo" | "manual"
    warnings: list[str] = field(default_factory=list)


class PriceService:
    def __init__(self, source: PriceSource | None = None, cache_dir: Path = CACHE_DIR, offline: bool = False):
        self.source = source or YahooSource()
        self.cache = _DiskCache(cache_dir / "prices.json")
        self.offline = offline

    def _latest(self, symbol: str) -> tuple[float, str]:
        key = f"latest:{symbol}"
        if (hit := self.cache.get(key, LATEST_TTL_S)) is not None:
            return tuple(hit)
        value = self.source.latest(symbol)
        self.cache.put(key, list(value))
        return value

    def monthly_history(self, symbol: str, start: date) -> list[tuple[date, float]]:
        key = f"history:{symbol}:{start.isoformat()}"
        if (hit := self.cache.get(key, HISTORY_TTL_S)) is not None:
            return [(date.fromisoformat(d), p) for d, p in hit]
        rows = self.source.monthly_history(symbol, start)
        self.cache.put(key, [(d.isoformat(), p) for d, p in rows])
        return rows

    def quotes(self, portfolio: Portfolio) -> Quotes:
        q = Quotes({}, {})
        today = datetime.now(timezone.utc).date()
        manual = portfolio.manual_prices
        for a in portfolio.assets:
            if not self.offline:
                try:
                    price, ccy = self._latest(a.price_symbol)
                    q.prices[a.ticker] = Price(a.ticker, Decimal(str(round(price, 4))), ccy, today)
                    q.sources[a.ticker] = self.source.name
                    continue
                except Exception as e:  # network, unknown symbol, rate limit
                    q.warnings.append(f"{a.ticker}: live price unavailable ({e}); using manual price.")
            if a.ticker in manual:
                q.prices[a.ticker] = manual[a.ticker]
                q.sources[a.ticker] = "manual"
            else:
                q.warnings.append(f"{a.ticker}: no price available.")

        for ccy in sorted({p.currency for p in q.prices.values()} - {"EUR"}):
            q.fx[ccy] = self._fx(ccy, manual, q)
        return q

    def _fx(self, ccy: str, manual: dict[str, Price], q: Quotes) -> float:
        if not self.offline and ccy in FX_SYMBOLS:
            try:
                per_eur, _ = self._latest(FX_SYMBOLS[ccy])
                q.sources[ccy] = self.source.name
                return round(1 / per_eur, 6)
            except Exception as e:
                q.warnings.append(f"{ccy}: live FX unavailable ({e}); using manual rate.")
        row = manual.get(f"EUR{ccy}")
        if row is None:
            raise ValueError(f"No FX rate for {ccy}: add a 'EUR{ccy}' row to the Prices sheet.")
        q.sources[ccy] = "manual"
        return round(1 / float(row.price), 6)

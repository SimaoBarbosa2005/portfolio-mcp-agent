"""The portfolio tools, independent of any transport. The MCP server and the evaluation agent
both call these. Every tool is read-only: none of them can place, modify or cancel an order.
"""
from __future__ import annotations

from dataclasses import asdict
from datetime import date
from pathlib import Path

from .backtest import annual_returns, dca_backtest, load_series
from .prices import PriceService, Quotes
from .rebalancing import drift, positions, simulate_purchase, suggest_contribution
from .workbook import read_portfolio

DISCLAIMER = "Suggestions only, based on the user's own plan. Not financial advice; no orders are placed."


class PortfolioTools:
    def __init__(self, workbook: str | Path, prices: PriceService | None = None):
        self.workbook = Path(workbook)
        self.prices = prices or PriceService()

    # Re-read on every call so edits to the workbook show up without restarting the server.
    def _load(self):
        portfolio = read_portfolio(self.workbook)
        return portfolio, self.prices.quotes(portfolio)

    def _positions(self):
        portfolio, quotes = self._load()
        return portfolio, quotes, positions(portfolio, quotes.prices, quotes.fx)

    @staticmethod
    def _meta(quotes: Quotes) -> dict:
        return {"price_sources": quotes.sources, "warnings": quotes.warnings, "note": DISCLAIMER}

    def read_portfolio(self) -> dict:
        portfolio, quotes, pos = self._positions()
        total = sum(p.value_eur for p in pos)
        invested = sum(p.invested_eur for p in pos)
        return {
            "plan": [{"group": g.name, "target_weight": float(g.target_weight)} for g in portfolio.groups],
            "positions": [{**asdict(p), "gain_eur": round(p.gain_eur, 2)} for p in pos],
            "total_value_eur": round(total, 2),
            "total_invested_eur": round(invested, 2),
            "total_gain_eur": round(total - invested, 2),
            "transactions": len(portfolio.transactions),
            "first_transaction": min((t.date for t in portfolio.transactions), default=None),
            "problems": portfolio.validate(),
            **self._meta(quotes),
        }

    def get_prices(self) -> dict:
        portfolio, quotes = self._load()
        return {
            "prices": {t: {"price": float(p.price), "currency": p.currency,
                           "as_of": p.as_of.isoformat() if p.as_of else None} for t, p in quotes.prices.items()},
            "eur_per_unit": quotes.fx,
            **self._meta(quotes),
        }

    def compute_drift(self) -> dict:
        portfolio, quotes, pos = self._positions()
        return {"total_value_eur": round(sum(p.value_eur for p in pos), 2),
                "groups": [asdict(d) for d in drift(portfolio, pos)], **self._meta(quotes)}

    def suggest_contribution(self, cash_eur: float) -> dict:
        portfolio, quotes, pos = self._positions()
        return {**suggest_contribution(portfolio, pos, float(cash_eur)), **self._meta(quotes)}

    def simulate_purchase(self, buys_eur: dict[str, float]) -> dict:
        portfolio, quotes, pos = self._positions()
        return {**simulate_purchase(portfolio, pos, {k: float(v) for k, v in buys_eur.items()}),
                **self._meta(quotes)}

    def return_history(self, since_year: int = 2020) -> dict:
        portfolio = read_portfolio(self.workbook)
        return annual_returns(portfolio, load_series(portfolio, self.prices, date(since_year, 1, 1)))

    def backtest_dca(self, monthly_eur: float, start_year: int = 2020, initial_eur: float = 0.0,
                     strategy: str = "plan") -> dict:
        portfolio = read_portfolio(self.workbook)
        series = load_series(portfolio, self.prices, date(start_year, 1, 1))
        return dca_backtest(portfolio, series, float(monthly_eur), float(initial_eur), strategy)

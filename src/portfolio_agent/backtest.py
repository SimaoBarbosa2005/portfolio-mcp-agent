"""Monthly investing (DCA) backtest of the user's plan on historical prices, and annual returns.

Prices are monthly adjusted closes (dividends reinvested), converted to EUR at each month's FX.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from .models import Portfolio
from .prices import FX_SYMBOLS, PriceService
from .rebalancing import Position, _water_fill


@dataclass
class Series:
    """ticker -> {month: price in EUR}, aligned on the months every asset has."""
    months: list[date]
    eur_prices: dict[str, dict[date, float]]


def _month(d: date) -> date:
    return d.replace(day=1)


def load_series(portfolio: Portfolio, prices: PriceService, start: date) -> Series:
    raw = {a.ticker: {_month(d): p for d, p in prices.monthly_history(a.price_symbol, start)}
           for a in portfolio.assets}
    fx = {}
    for ccy in {a.currency for a in portfolio.assets} - {"EUR"}:
        fx[ccy] = {_month(d): 1 / p for d, p in prices.monthly_history(FX_SYMBOLS[ccy], start)}
    months = sorted(set.intersection(*(set(s) for s in raw.values()), *(set(s) for s in fx.values())))
    if not months:
        raise ValueError("No common monthly history for all assets.")
    eur = {a.ticker: {m: raw[a.ticker][m] * (fx[a.currency][m] if a.currency != "EUR" else 1) for m in months}
           for a in portfolio.assets}
    return Series(months, eur)


def _xirr(flows: list[tuple[date, float]]) -> float | None:
    """Annualised money-weighted return. flows: negative = money in, positive = final value."""
    t0 = flows[0][0]

    def npv(r):
        return sum(v / (1 + r) ** ((d - t0).days / 365.25) for d, v in flows)

    lo, hi = -0.99, 10.0
    if npv(lo) * npv(hi) > 0:
        return None
    for _ in range(200):
        mid = (lo + hi) / 2
        if npv(lo) * npv(mid) <= 0:
            hi = mid
        else:
            lo = mid
    return (lo + hi) / 2


def dca_backtest(portfolio: Portfolio, series: Series, monthly_eur: float, initial_eur: float = 0.0,
                 strategy: str = "plan") -> dict:
    """strategy "plan": split each month by target weights (equal inside a group).
    strategy "rebalance": send each month's cash to the most underweight groups (buy-only)."""
    if strategy not in ("plan", "rebalance"):
        raise ValueError("strategy must be 'plan' or 'rebalance'")
    groups = {g.name: float(g.target_weight) for g in portfolio.groups}
    members = {g: [a.ticker for a in portfolio.assets if a.group == g] for g in groups}
    units = {a.ticker: 0.0 for a in portfolio.assets}
    invested = 0.0
    flows, curve = [], []
    # Drawdown is measured on a unit price (like a fund's NAV), so new contributions do not hide losses.
    shares, peak_nav, max_dd = 0.0, 0.0, 0.0

    for i, m in enumerate(series.months):
        cash = monthly_eur + (initial_eur if i == 0 else 0.0)
        px = {t: series.eur_prices[t][m] for t in units}
        value_before = sum(units[t] * px[t] for t in units)
        nav = value_before / shares if shares else 1.0
        peak_nav = max(peak_nav, nav)
        max_dd = max(max_dd, 1 - nav / peak_nav)
        shares += cash / nav
        if strategy == "plan":
            by_group = {g: cash * w for g, w in groups.items()}
        else:
            values = {g: sum(units[t] * px[t] for t in members[g]) for g in groups}
            by_group = _water_fill(values, groups, cash)
        for g, amount in by_group.items():
            for t in members[g]:
                units[t] += amount / len(members[g]) / px[t]
        invested += cash
        flows.append((m, -cash))
        value = sum(units[t] * px[t] for t in units)
        curve.append({"month": m.isoformat(), "invested_eur": round(invested, 2), "value_eur": round(value, 2)})

    final = curve[-1]["value_eur"]
    irr = _xirr(flows + [(series.months[-1], final)])
    return {
        "strategy": strategy, "start": series.months[0].isoformat(), "end": series.months[-1].isoformat(),
        "months": len(series.months), "monthly_eur": monthly_eur, "initial_eur": initial_eur,
        "invested_eur": round(invested, 2), "final_value_eur": final,
        "gain_eur": round(final - invested, 2),
        "total_return_pct": round((final / invested - 1) * 100, 2),
        "annualised_return_pct": round(irr * 100, 2) if irr is not None else None,
        "max_drawdown_pct": round(max_dd * 100, 2),
        "yearly": [c for c in curve if c["month"][5:7] == "12" or c is curve[-1]],
        "note": "Past returns do not predict future returns. Fees, taxes and spreads are not included.",
    }


def annual_returns(portfolio: Portfolio, series: Series) -> dict:
    """Calendar-year returns in EUR per asset, from month-start prices (last year is year-to-date)."""
    years = sorted({m.year for m in series.months})
    out = {}
    for a in portfolio.assets:
        p = series.eur_prices[a.ticker]
        rows = {}
        for y in years:
            months = [m for m in series.months if m.year == y]
            nxt = [m for m in series.months if m.year == y + 1]
            end = nxt[0] if nxt else months[-1]
            if months and end != months[0]:
                rows[str(y) + ("" if nxt else " (to date)")] = round((p[end] / p[months[0]] - 1) * 100, 2)
        out[a.ticker] = rows
    return {"currency": "EUR", "returns_pct": out,
            "note": "Month-start to month-start adjusted closes, dividends reinvested."}

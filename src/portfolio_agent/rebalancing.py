"""Valuation, drift from the plan, and how to split new cash without selling anything.

All money values are in EUR. Inside a group the plan has no per-asset weights, so a group's
money is split equally between its assets (the agent can explain alternatives).
"""
from __future__ import annotations

from dataclasses import asdict, dataclass

from .models import Portfolio, Price

CENT = 0.01


@dataclass
class Position:
    ticker: str
    group: str
    quantity: float
    price: float
    currency: str
    value_eur: float
    invested_eur: float

    @property
    def gain_eur(self) -> float:
        return self.value_eur - self.invested_eur


@dataclass
class GroupDrift:
    group: str
    value_eur: float
    weight: float
    target_weight: float
    drift_pp: float       # percentage points, positive = overweight
    gap_eur: float        # money needed to reach target at today's total, negative = overweight


def to_eur(amount: float, currency: str, fx: dict[str, float]) -> float:
    """fx maps currency -> EUR per 1 unit, e.g. {"USD": 0.92}."""
    if currency == "EUR":
        return amount
    if currency not in fx:
        raise ValueError(f"No FX rate for {currency}")
    return amount * fx[currency]


def positions(portfolio: Portfolio, prices: dict[str, Price], fx: dict[str, float]) -> list[Position]:
    qty = portfolio.quantities()
    invested = portfolio.invested()
    out = []
    for a in portfolio.assets:
        if a.ticker not in prices:
            raise ValueError(f"No price for {a.ticker}")
        p = prices[a.ticker]
        q = float(qty[a.ticker])
        out.append(Position(a.ticker, a.group, q, float(p.price), p.currency,
                            round(to_eur(q * float(p.price), p.currency, fx), 2),
                            round(to_eur(float(invested[a.ticker]), a.currency, fx), 2)))
    return out


def drift(portfolio: Portfolio, pos: list[Position]) -> list[GroupDrift]:
    total = sum(p.value_eur for p in pos)
    out = []
    for g in portfolio.groups:
        value = sum(p.value_eur for p in pos if p.group == g.name)
        w = value / total if total else 0.0
        t = float(g.target_weight)
        out.append(GroupDrift(g.name, round(value, 2), round(w, 4), t,
                              round((w - t) * 100, 2), round(t * total - value, 2)))
    return out


def _water_fill(values: dict[str, float], weights: dict[str, float], cash: float) -> dict[str, float]:
    """Gives cash to the most underweight groups first, until their value/target ratios level out.

    Finds L with sum(max(0, L*w - v)) == cash; each group ends at max(v, L*w).
    """
    keys = sorted((k for k in values if weights[k] > 0), key=lambda k: values[k] / weights[k])
    if not keys or cash <= 0:
        return {k: 0.0 for k in values}
    sum_v = sum_w = 0.0
    level = 0.0
    for i, k in enumerate(keys):
        sum_v += values[k]
        sum_w += weights[k]
        level = (cash + sum_v) / sum_w
        nxt = keys[i + 1] if i + 1 < len(keys) else None
        if nxt is None or level <= values[nxt] / weights[nxt]:
            break
    return {k: max(0.0, level * weights[k] - values[k]) if weights.get(k, 0) > 0 else 0.0 for k in values}


def _round_to_cash(raw: dict[str, float], cash: float) -> dict[str, float]:
    """Rounds to cents and puts the rounding remainder on the largest amount, so the total is exact."""
    out = {k: round(v, 2) for k, v in raw.items()}
    diff = round(cash - sum(out.values()), 2)
    if out and diff:
        k = max(out, key=out.get)
        out[k] = round(out[k] + diff, 2)
    return out


def suggest_contribution(portfolio: Portfolio, pos: list[Position], cash: float) -> dict:
    """How to invest `cash` EUR to get as close to the plan as possible, buying only."""
    if cash <= 0:
        raise ValueError("cash must be positive")
    values = {g.name: sum(p.value_eur for p in pos if p.group == g.name) for g in portfolio.groups}
    weights = {g.name: float(g.target_weight) for g in portfolio.groups}
    by_group = _water_fill(values, weights, cash)

    by_asset: dict[str, float] = {}
    for g in portfolio.groups:
        members = [a.ticker for a in portfolio.assets if a.group == g.name]
        for t in members:
            by_asset[t] = by_group[g.name] / len(members) if members else 0.0
    by_asset = {t: v for t, v in _round_to_cash(by_asset, cash).items() if v > 0}

    after = simulate_purchase(portfolio, pos, by_asset)
    return {"cash_eur": cash, "buy_eur": by_asset,
            "by_group_eur": {k: round(v, 2) for k, v in by_group.items() if v > CENT / 2},
            "drift_after": after["drift_after"]}


def simulate_purchase(portfolio: Portfolio, pos: list[Position], buys_eur: dict[str, float]) -> dict:
    """Drift after spending the given EUR amounts on the given tickers (at today's prices)."""
    unknown = set(buys_eur) - {p.ticker for p in pos}
    if unknown:
        raise ValueError(f"Unknown ticker(s): {', '.join(sorted(unknown))}")
    if any(v < 0 for v in buys_eur.values()):
        raise ValueError("Amounts must be positive; this tool never simulates sales.")
    new_pos = [Position(p.ticker, p.group, p.quantity, p.price, p.currency,
                        round(p.value_eur + buys_eur.get(p.ticker, 0.0), 2), p.invested_eur) for p in pos]
    return {"buys_eur": buys_eur, "total_eur": round(sum(buys_eur.values()), 2),
            "drift_before": [asdict(d) for d in drift(portfolio, pos)],
            "drift_after": [asdict(d) for d in drift(portfolio, new_pos)]}

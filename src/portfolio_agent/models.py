from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal


@dataclass(frozen=True)
class Group:
    """An allocation bucket of the plan, e.g. "World ETF" at 60%."""
    name: str
    target_weight: Decimal


@dataclass(frozen=True)
class Asset:
    ticker: str
    name: str
    group: str
    currency: str = "EUR"
    yahoo_ticker: str = ""
    isin: str = ""

    @property
    def price_symbol(self) -> str:
        return self.yahoo_ticker or self.ticker


@dataclass(frozen=True)
class Transaction:
    date: date
    ticker: str
    quantity: Decimal  # negative for a sale
    price: Decimal     # in the asset's currency
    fee: Decimal = Decimal(0)


@dataclass(frozen=True)
class Price:
    ticker: str
    price: Decimal
    currency: str
    as_of: date | None = None


@dataclass
class Portfolio:
    groups: list[Group]
    assets: list[Asset]
    transactions: list[Transaction] = field(default_factory=list)
    manual_prices: dict[str, Price] = field(default_factory=dict)

    def asset(self, ticker: str) -> Asset:
        for a in self.assets:
            if a.ticker == ticker:
                return a
        raise KeyError(f"Unknown ticker {ticker!r}")

    def quantities(self) -> dict[str, Decimal]:
        q = {a.ticker: Decimal(0) for a in self.assets}
        for t in self.transactions:
            q[t.ticker] = q.get(t.ticker, Decimal(0)) + t.quantity
        return q

    def invested(self) -> dict[str, Decimal]:
        """Net cash put into each asset (buys minus sales, fees included), in its currency."""
        out = {a.ticker: Decimal(0) for a in self.assets}
        for t in self.transactions:
            out[t.ticker] = out.get(t.ticker, Decimal(0)) + t.quantity * t.price + t.fee
        return out

    def validate(self) -> list[str]:
        problems = []
        total = sum(g.target_weight for g in self.groups)
        if abs(total - 1) > Decimal("0.001"):
            problems.append(f"Group target weights add up to {total:.2%}, not 100%.")
        names = {g.name for g in self.groups}
        problems += [f"Asset {a.ticker} is in unknown group {a.group!r}." for a in self.assets if a.group not in names]
        known = {a.ticker for a in self.assets}
        problems += sorted({f"Transaction for unknown ticker {t.ticker!r}." for t in self.transactions
                            if t.ticker not in known})
        return problems

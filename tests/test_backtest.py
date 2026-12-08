from datetime import date
from decimal import Decimal

import pytest

from portfolio_agent.backtest import Series, _xirr, annual_returns, dca_backtest, load_series
from portfolio_agent.models import Asset, Group, Portfolio
from portfolio_agent.prices import PriceService

MONTHS = [date(2024, m, 1) for m in range(1, 13)] + [date(2025, 1, 1)]


def plan():
    return Portfolio([Group("A", Decimal("0.5")), Group("B", Decimal("0.5"))],
                     [Asset("X", "", "A"), Asset("Y", "", "B", "USD")])


def test_flat_prices_return_zero():
    s = Series(MONTHS, {"X": {m: 10.0 for m in MONTHS}, "Y": {m: 5.0 for m in MONTHS}})
    r = dca_backtest(plan(), s, 100)
    assert r["invested_eur"] == 1300.0 and r["final_value_eur"] == 1300.0
    assert abs(r["annualised_return_pct"]) < 0.01 and r["max_drawdown_pct"] == 0.0


def test_doubling_and_drawdown():
    x = {m: 10.0 for m in MONTHS}
    x[MONTHS[-1]] = 20.0
    y = {m: 10.0 for m in MONTHS}
    y[MONTHS[5]] = 5.0
    r = dca_backtest(plan(), Series(MONTHS, {"X": x, "Y": y}), 100)
    # X: 12 buys of 50 at 10 + 1 at 20 = 62.5 units * 20 = 1250
    # Y: 12 buys of 50 at 10 + 1 at 5 = 70 units * 10 = 700
    assert r["final_value_eur"] == pytest.approx(1950, abs=0.01)
    # Y halves in month 5 while X is flat: the 50/50 unit price falls 25% from its peak
    assert r["max_drawdown_pct"] == pytest.approx(25.0, abs=0.01)


def test_rebalance_strategy_fills_lagging_group():
    x = {m: 10.0 * (1.1 ** i) for i, m in enumerate(MONTHS)}
    y = {m: 10.0 for m in MONTHS}
    r_plan = dca_backtest(plan(), Series(MONTHS, {"X": x, "Y": y}), 100, strategy="plan")
    r_reb = dca_backtest(plan(), Series(MONTHS, {"X": x, "Y": y}), 100, strategy="rebalance")
    assert r_plan["invested_eur"] == r_reb["invested_eur"]
    assert r_reb["final_value_eur"] < r_plan["final_value_eur"]  # bought more of the flat asset


def test_xirr_simple_year():
    assert _xirr([(date(2024, 1, 1), -100), (date(2025, 1, 1), 110)]) == pytest.approx(0.0998, abs=1e-3)


class Source:
    name = "fake"

    def latest(self, s):
        raise NotImplementedError

    def monthly_history(self, symbol, start):
        base = {"X": 10.0, "Y": 20.0, "EURUSD=X": 1.25}[symbol]
        return [(m, base * (1.01 ** i) if symbol != "EURUSD=X" else base) for i, m in enumerate(MONTHS)]


def test_load_series_converts_usd_and_annual_returns(tmp_path):
    s = load_series(plan(), PriceService(Source(), cache_dir=tmp_path), date(2024, 1, 1))
    assert s.eur_prices["Y"][MONTHS[0]] == pytest.approx(16.0)
    r = annual_returns(plan(), s)["returns_pct"]["X"]
    assert r["2024"] == pytest.approx((1.01 ** 12 - 1) * 100, abs=0.01)

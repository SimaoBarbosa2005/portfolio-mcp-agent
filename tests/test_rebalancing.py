from datetime import date
from decimal import Decimal

import pytest

from portfolio_agent.models import Asset, Group, Portfolio, Price, Transaction
from portfolio_agent.rebalancing import drift, positions, simulate_purchase, suggest_contribution

D = date(2026, 1, 1)


def portfolio(values: dict[str, float]):
    """Each asset priced at 1 EUR, so quantity == value."""
    p = Portfolio(
        groups=[Group("World", Decimal("0.6")), Group("SP500", Decimal("0.25")), Group("Stocks", Decimal("0.15"))],
        assets=[Asset("VWCE", "", "World"), Asset("SC0J", "", "SP500"),
                Asset("MSFT", "", "Stocks", "USD"), Asset("KO", "", "Stocks", "USD")],
        transactions=[Transaction(D, t, Decimal(str(v)), Decimal(1)) for t, v in values.items()],
    )
    prices = {a.ticker: Price(a.ticker, Decimal(1), "EUR") for a in p.assets}
    return p, positions(p, prices, {"USD": 1.0})


def test_drift_in_percentage_points():
    p, pos = portfolio({"VWCE": 500, "SC0J": 300, "MSFT": 100, "KO": 100})
    d = {x.group: x for x in drift(p, pos)}
    assert d["World"].drift_pp == -10.0 and d["World"].gap_eur == 100.0
    assert d["SP500"].drift_pp == 5.0
    assert d["Stocks"].weight == 0.2


def test_contribution_fills_underweight_group_first():
    p, pos = portfolio({"VWCE": 500, "SC0J": 300, "MSFT": 100, "KO": 100})
    s = suggest_contribution(p, pos, 100)
    assert s["buy_eur"] == {"VWCE": 100.0}


def test_contribution_large_enough_reaches_plan_exactly():
    p, pos = portfolio({"VWCE": 500, "SC0J": 300, "MSFT": 100, "KO": 100})
    s = suggest_contribution(p, pos, 1000)
    # total 2000 -> targets 1200 / 500 / 300
    assert s["by_group_eur"] == {"World": 700.0, "SP500": 200.0, "Stocks": 100.0}
    assert s["buy_eur"]["MSFT"] == s["buy_eur"]["KO"] == 50.0
    assert all(abs(d["drift_pp"]) < 0.01 for d in s["drift_after"])


def test_contribution_amounts_add_up_to_cash():
    p, pos = portfolio({"VWCE": 123.45, "SC0J": 67.89, "MSFT": 10, "KO": 0})
    s = suggest_contribution(p, pos, 300)
    assert round(sum(s["buy_eur"].values()), 2) == 300.0


def test_empty_portfolio_follows_plan():
    p, pos = portfolio({})
    s = suggest_contribution(p, pos, 800)
    assert s["by_group_eur"] == {"World": 480.0, "SP500": 200.0, "Stocks": 120.0}


def test_simulate_rejects_sales_and_unknown_tickers():
    p, pos = portfolio({"VWCE": 100})
    with pytest.raises(ValueError):
        simulate_purchase(p, pos, {"VWCE": -10})
    with pytest.raises(ValueError):
        simulate_purchase(p, pos, {"TSLA": 10})


def test_fx_conversion():
    p, _ = portfolio({"MSFT": 10})  # bought at 1 USD each
    prices = {a.ticker: Price(a.ticker, Decimal(1), "EUR") for a in p.assets}
    prices["MSFT"] = Price("MSFT", Decimal(100), "USD")
    pos = {x.ticker: x for x in positions(p, prices, {"USD": 0.9})}
    assert pos["MSFT"].value_eur == 900.0
    assert pos["MSFT"].invested_eur == 9.0  # bought 10 at 1 USD

from decimal import Decimal

import openpyxl

from portfolio_agent.example import build
from portfolio_agent.plan_import import import_plan
from portfolio_agent.workbook import read_portfolio


def test_example_workbook_reads_and_validates(tmp_path):
    p = read_portfolio(build(tmp_path / "ex.xlsx"))
    assert p.validate() == []
    assert {g.name: g.target_weight for g in p.groups}["World ETF"] == Decimal("0.6")
    assert len(p.transactions) == 48
    assert p.quantities()["VWCE"] > 0
    assert p.manual_prices["MSFT"].currency == "USD"


def test_plan_import_splits_bucket_tickers(tmp_path):
    src = tmp_path / "plan.xlsx"
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["Category", "%", "Monthly", "ISIN", "Ticker at broker"])
    ws.append(["World ETF", 0.6, 180, "IE00BK5BQT80", "VWCE.DE"])
    ws.append(["S&P 500", 0.25, 75, "IE00B3YCGJ38", "SC0J.DE"])
    ws.append(["Stocks", 0.15, 45, "", "KO.US / MSFT.US"])
    ws.append(["Notes: free text row"])
    wb.save(src)

    p = read_portfolio(import_plan(src, None, tmp_path / "out.xlsx"))
    assert p.validate() == []
    assert [(a.ticker, a.yahoo_ticker, a.currency) for a in p.assets] == [
        ("VWCE", "VWCE.DE", "EUR"), ("SC0J", "SC0J.DE", "EUR"), ("KO", "KO", "USD"), ("MSFT", "MSFT", "USD")]


def test_validate_flags_bad_weights():
    from portfolio_agent.models import Asset, Group, Portfolio
    p = Portfolio([Group("A", Decimal("0.5"))], [Asset("X", "X", "B")])
    assert len(p.validate()) == 2

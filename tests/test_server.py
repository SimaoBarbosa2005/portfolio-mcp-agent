import asyncio
import json

from portfolio_agent.example import build
from portfolio_agent.prices import PriceService
from portfolio_agent.server import build_server
from portfolio_agent.tools import PortfolioTools


def make_tools(tmp_path):
    return PortfolioTools(build(tmp_path / "ex.xlsx"), PriceService(offline=True, cache_dir=tmp_path))


def test_tools_are_listed_read_only(tmp_path):
    server = build_server(make_tools(tmp_path))
    tools = asyncio.run(server.list_tools())
    assert {t.name for t in tools} == {"read_portfolio", "get_prices", "compute_drift",
                                       "suggest_contribution", "simulate_purchase",
                                       "return_history", "backtest_dca"}
    assert all(t.annotations.read_only_hint for t in tools)
    assert not any("path" in str(t.input_schema) for t in tools)


def test_call_suggest_contribution_through_server(tmp_path):
    server = build_server(make_tools(tmp_path))
    result = asyncio.run(server.call_tool("suggest_contribution", {"cash_eur": 300}))
    assert not result.is_error
    data = json.loads(result.content[0].text)
    assert round(sum(data["buy_eur"].values()), 2) == 300.0
    assert data["price_sources"]["VWCE"] == "manual"


def test_example_is_off_plan_in_the_expected_direction(tmp_path):
    d = {g["group"]: g for g in make_tools(tmp_path).compute_drift()["groups"]}
    assert d["S&P 500 ETF"]["drift_pp"] < 0 < d["Individual stocks"]["drift_pp"]


def test_read_portfolio_totals(tmp_path):
    r = make_tools(tmp_path).read_portfolio()
    assert r["problems"] == []
    assert r["total_invested_eur"] > 3000
    assert abs(r["total_value_eur"] - sum(p["value_eur"] for p in r["positions"])) < 0.05

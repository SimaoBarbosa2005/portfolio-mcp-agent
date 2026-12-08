"""MCP server (stdio). Exposes the read-only portfolio tools to any MCP client.

    PORTFOLIO_PATH=portfolio.xlsx portfolio-mcp
    portfolio-mcp --workbook portfolio.xlsx [--offline]

The workbook path is fixed when the server starts. No tool takes a file path, so a client
cannot make the server read any other file.
"""
from __future__ import annotations

import argparse
import os
from pathlib import Path

from mcp.server.mcpserver import MCPServer
from mcp.types import ToolAnnotations

from .prices import PriceService
from .tools import PortfolioTools

INSTRUCTIONS = """Tools to analyse the user's own investment portfolio against their own allocation plan.
All money is in EUR unless stated. The tools are read-only: you cannot buy or sell anything.
When the user asks what to buy, call suggest_contribution, then explain the numbers (drift before/after).
Always say where prices came from (live or manual) and repeat any warnings. Never present this as financial advice."""

READ = ToolAnnotations(read_only_hint=True, destructive_hint=False, idempotent_hint=True, open_world_hint=True)


def build_server(tools: PortfolioTools) -> MCPServer:
    server = MCPServer("portfolio", instructions=INSTRUCTIONS)

    @server.tool(annotations=READ)
    def read_portfolio() -> dict:
        """Positions, values, amount invested and gain per asset, plus the allocation plan."""
        return tools.read_portfolio()

    @server.tool(annotations=READ)
    def get_prices() -> dict:
        """Latest price of every asset in the plan and the FX rates used (EUR per unit)."""
        return tools.get_prices()

    @server.tool(annotations=READ)
    def compute_drift() -> dict:
        """Each group's current weight vs. its target, in percentage points, and the EUR gap to target."""
        return tools.compute_drift()

    @server.tool(annotations=READ)
    def suggest_contribution(cash_eur: float) -> dict:
        """How to split new cash (EUR) across assets to get closest to the plan, buying only. Shows drift after."""
        return tools.suggest_contribution(cash_eur)

    @server.tool(annotations=READ)
    def simulate_purchase(buys_eur: dict[str, float]) -> dict:
        """Drift before and after buying the given EUR amounts per ticker, e.g. {"VWCE": 200, "KO": 100}.
        A simulation only: nothing is bought."""
        return tools.simulate_purchase(buys_eur)

    @server.tool(annotations=READ)
    def return_history(since_year: int = 2020) -> dict:
        """Calendar-year returns in EUR of each asset in the plan since a year (dividends reinvested)."""
        return tools.return_history(since_year)

    @server.tool(annotations=READ)
    def backtest_dca(monthly_eur: float, start_year: int = 2020, initial_eur: float = 0.0,
                     strategy: str = "plan") -> dict:
        """Backtest investing monthly_eur every month in the plan since start_year.
        strategy "plan" splits by target weights; "rebalance" sends cash to underweight groups.
        Returns invested, final value, annualised return and max drawdown."""
        return tools.backtest_dca(monthly_eur, start_year, initial_eur, strategy)

    return server


def main() -> None:
    ap = argparse.ArgumentParser(description="Portfolio MCP server (stdio)")
    ap.add_argument("--workbook", default=os.environ.get("PORTFOLIO_PATH", "examples/example_portfolio.xlsx"))
    ap.add_argument("--offline", action="store_true", help="manual prices from the workbook only")
    a = ap.parse_args()
    path = Path(a.workbook).resolve()
    if not path.exists():
        raise SystemExit(f"Workbook not found: {path}")
    build_server(PortfolioTools(path, PriceService(offline=a.offline, cache_dir=path.parent / ".cache"))).run("stdio")


if __name__ == "__main__":
    main()

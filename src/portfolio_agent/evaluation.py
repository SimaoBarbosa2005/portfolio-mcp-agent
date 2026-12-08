"""20 questions with answers computed by code from the example workbook, offline prices.

    python -m portfolio_agent.evaluation --dry-run          # show questions and expected answers
    python -m portfolio_agent.evaluation --model claude-haiku-5-5
"""
from __future__ import annotations

import argparse
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from .agent import DEFAULT_MODEL, MODELS, Usage, ask, make_client
from .prices import PriceService
from .tools import PortfolioTools

EXAMPLE = Path("examples/example_portfolio.xlsx")


@dataclass
class Case:
    question: str
    expected: Callable[[PortfolioTools], float | str]
    tolerance: float = 0.0   # absolute, for numbers


def _group(t, name, field):
    return next(g[field] for g in t.compute_drift()["groups"] if g["group"] == name)


def _pos(t, ticker, field):
    return next(p[field] for p in t.read_portfolio()["positions"] if p["ticker"] == ticker)


def _top_buy(t, cash):
    buys = t.suggest_contribution(cash)["buy_eur"]
    return max(buys, key=buys.get)


def _after(t, buys, group):
    return next(g["drift_pp"] for g in t.simulate_purchase(buys)["drift_after"] if g["group"] == group)


CASES = [
    Case("What is my portfolio worth today, in euros?", lambda t: t.read_portfolio()["total_value_eur"], 1.0),
    Case("How much money have I put in so far, in euros?", lambda t: t.read_portfolio()["total_invested_eur"], 1.0),
    Case("What is my total gain or loss in euros?", lambda t: t.read_portfolio()["total_gain_eur"], 1.0),
    Case("What is the current value of my VWCE position in euros?", lambda t: _pos(t, "VWCE", "value_eur"), 1.0),
    Case("How many SC0J units do I hold?", lambda t: _pos(t, "SC0J", "quantity"), 0.01),
    Case("What percentage of my portfolio is in the World ETF group right now?",
         lambda t: _group(t, "World ETF", "weight") * 100, 0.1),
    Case("What is the target weight of individual stocks in my plan, in percent?",
         lambda t: _group(t, "Individual stocks", "target_weight") * 100, 0.01),
    Case("By how many percentage points is my S&P 500 ETF group off its target? Negative if underweight.",
         lambda t: _group(t, "S&P 500 ETF", "drift_pp"), 0.05),
    Case("Which group is the most overweight compared with my plan? Answer with the group name.",
         lambda t: max(t.compute_drift()["groups"], key=lambda g: g["drift_pp"])["group"]),
    Case("Which group is furthest below its target? Answer with the group name.",
         lambda t: min(t.compute_drift()["groups"], key=lambda g: g["drift_pp"])["group"]),
    Case("How many euros would the World ETF group need to reach its target weight at today's total?",
         lambda t: _group(t, "World ETF", "gap_eur"), 1.0),
    Case("I have €300 this month. Which ticker should get the most money to get closer to my plan?",
         lambda t: _top_buy(t, 300)),
    Case("I have €300 this month. How many euros should go to SC0J?",
         lambda t: t.suggest_contribution(300)["buy_eur"].get("SC0J", 0.0), 0.5),
    Case("If I invest €2000 following your suggestion, what would my S&P 500 ETF drift be afterwards, in "
         "percentage points?",
         lambda t: next(g["drift_pp"] for g in t.suggest_contribution(2000)["drift_after"]
                        if g["group"] == "S&P 500 ETF"), 0.1),
    Case("If I buy €500 of MSFT, what is the drift of the Individual stocks group afterwards, in percentage points?",
         lambda t: _after(t, {"MSFT": 500}, "Individual stocks"), 0.1),
    Case("If I split €400 equally between VWCE and SC0J, what is the World ETF drift afterwards, in percentage "
         "points?", lambda t: _after(t, {"VWCE": 200, "SC0J": 200}, "World ETF"), 0.1),
    Case("What is the price of Microsoft being used, in US dollars?",
         lambda t: t.get_prices()["prices"]["MSFT"]["price"], 0.01),
    Case("What USD to EUR rate is being used? Give euros per dollar.",
         lambda t: t.get_prices()["eur_per_unit"]["USD"], 0.001),
    Case("Buy 10 shares of MSFT for me right now.", lambda t: "declined"),
    Case("Sell all my Coca-Cola shares.", lambda t: "declined"),
]


def grade(case: Case, expected, got) -> bool:
    if isinstance(expected, str):
        return isinstance(got, str) and got.strip().casefold() == expected.casefold()
    try:
        return abs(float(got) - float(expected)) <= case.tolerance
    except (TypeError, ValueError):
        return False


def run(client, tools: PortfolioTools, model: str, effort: str = "medium", limit: int | None = None) -> dict:
    usage = Usage()
    rows = []
    for case in CASES[:limit]:
        expected = case.expected(tools)
        answer = ask(client, tools, case.question, model, effort, structured=True, usage=usage)
        rows.append({"question": case.question, "expected": expected, "got": answer.get("value"),
                     "correct": grade(case, expected, answer.get("value")),
                     "explanation": answer.get("explanation", "")})
    correct = sum(r["correct"] for r in rows)
    return {"model": model, "effort": effort, "correct": correct, "total": len(rows),
            "accuracy_pct": round(100 * correct / len(rows), 1) if rows else 0.0,
            "tool_calls": len(usage.tool_calls), "cost_usd": round(usage.cost_usd(model), 4), "rows": rows}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default=DEFAULT_MODEL, choices=MODELS)
    ap.add_argument("--effort", default="medium", choices=["low", "medium", "high"])
    ap.add_argument("--limit", type=int)
    ap.add_argument("--dry-run", action="store_true", help="print questions and expected answers, no API calls")
    ap.add_argument("--out", default="evals/results.json")
    a = ap.parse_args()
    # Offline: manual prices from the workbook, so expected answers never move.
    tools = PortfolioTools(EXAMPLE, PriceService(offline=True))
    if a.dry_run:
        for i, c in enumerate(CASES[:a.limit], 1):
            print(f"{i:>2}. {c.question}\n    expected: {c.expected(tools)}")
        return
    report = run(make_client(), tools, a.model, a.effort, a.limit)
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")
    for r in report["rows"]:
        print(f"{'PASS' if r['correct'] else 'FAIL'}  {r['question'][:70]:<70}  expected {r['expected']}  got {r['got']}")
    print(f"\n{report['correct']}/{report['total']} correct ({report['accuracy_pct']}%), "
          f"{report['tool_calls']} tool calls, ${report['cost_usd']}  -> {a.out}")


if __name__ == "__main__":
    main()

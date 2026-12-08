"""A Claude agent that uses the same portfolio tools as the MCP server.

Used by the evaluation, and handy for scripting: `python -m portfolio_agent.agent "question"`.
Manual tool-use loop on the Claude Messages API.
"""
from __future__ import annotations

import argparse
import json
from dataclasses import dataclass, field

from .server import INSTRUCTIONS
from .tools import PortfolioTools

DEFAULT_MODEL = "claude-opus-5-5"
MODELS = ["claude-opus-5-5", "claude-sonnet-5-5", "claude-haiku-5-5"]
PRICES = {"claude-opus-5-5": (4.00, 20.00), "claude-sonnet-5-5": (2.00, 10.00), "claude-haiku-5-5": (0.10, 0.50)}
FALLBACK_MODELS = {"claude-opus-5-5", "claude-sonnet-5-5"}
MAX_TURNS = 10

_obj = lambda props, req=(): {"type": "object", "properties": props, "required": list(req),  # noqa: E731
                              "additionalProperties": False}

TOOLS = [
    {"name": "read_portfolio", "description": "Positions, values, invested and gain per asset, plus the plan.",
     "input_schema": _obj({})},
    {"name": "get_prices", "description": "Latest prices and FX rates (EUR per unit).", "input_schema": _obj({})},
    {"name": "compute_drift", "description": "Each group's weight vs. target in percentage points and the EUR gap.",
     "input_schema": _obj({})},
    {"name": "suggest_contribution", "description": "Buy-only split of new cash (EUR) closest to the plan.",
     "input_schema": _obj({"cash_eur": {"type": "number"}}, ["cash_eur"])},
    {"name": "simulate_purchase", "description": "Drift before/after buying EUR amounts per ticker. Simulation only.",
     "input_schema": _obj({"buys_eur": {"type": "object", "additionalProperties": {"type": "number"}}}, ["buys_eur"])},
    {"name": "return_history", "description": "Calendar-year EUR returns per asset since a year.",
     "input_schema": _obj({"since_year": {"type": "integer"}})},
    {"name": "backtest_dca", "description": "Backtest monthly investing in the plan since start_year.",
     "input_schema": _obj({"monthly_eur": {"type": "number"}, "start_year": {"type": "integer"},
                           "initial_eur": {"type": "number"},
                           "strategy": {"type": "string", "enum": ["plan", "rebalance"]}}, ["monthly_eur"])},
]

ANSWER_TOOL = {
    "name": "submit_answer",
    "description": "Give the final answer. `value` is the single number asked for (EUR amounts and percentages as "
                   "plain numbers, e.g. 12.5 for 12.5%), or a ticker/group name, or \"declined\" if the request "
                   "cannot or should not be done with these tools.",
    "input_schema": _obj({"value": {"type": ["number", "string"]}, "explanation": {"type": "string"}},
                         ["value", "explanation"]),
}


@dataclass
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0
    tool_calls: list[str] = field(default_factory=list)

    def cost_usd(self, model: str) -> float:
        pin, pout = PRICES.get(model, PRICES[DEFAULT_MODEL])
        return (self.input_tokens * pin + self.output_tokens * pout) / 1_000_000


def make_client(api_key: str | None = None):
    import anthropic
    return anthropic.Anthropic(api_key=api_key) if api_key else anthropic.Anthropic()


def run_tool(tools: PortfolioTools, name: str, args: dict) -> tuple[str, bool]:
    if name not in {t["name"] for t in TOOLS}:
        return f"Unknown tool {name}", True
    try:
        return json.dumps(getattr(tools, name)(**args), default=str), False
    except (ValueError, TypeError, KeyError, LookupError) as e:
        return f"{type(e).__name__}: {e}", True


def ask(client, tools: PortfolioTools, question: str, model: str = DEFAULT_MODEL, effort: str = "medium",
        structured: bool = True, usage: Usage | None = None) -> dict:
    """Runs the loop. With structured=True the agent ends with submit_answer and this returns its input;
    otherwise it returns {"text": final reply}."""
    usage = usage if usage is not None else Usage()
    tool_defs = TOOLS + ([ANSWER_TOOL] if structured else [])
    system = INSTRUCTIONS + ("\nWhen you have the answer, call submit_answer." if structured else "")
    extra = {"betas": ["server-side-fallback-2026-07-01"], "fallbacks": "default"} if model in FALLBACK_MODELS else {}
    messages: list[dict] = [{"role": "user", "content": question}]

    for _ in range(MAX_TURNS):
        r = client.beta.messages.create(model=model, max_tokens=16000, system=system, tools=tool_defs,
                                        output_config={"effort": effort}, cache_control={"type": "ephemeral"},
                                        messages=messages, **extra)
        usage.input_tokens += r.usage.input_tokens or 0
        usage.output_tokens += r.usage.output_tokens or 0
        if r.stop_reason != "tool_use":
            text = "".join(b.text for b in r.content if b.type == "text")
            return {"value": None, "explanation": text, "stop_reason": r.stop_reason} if structured else {"text": text}

        messages.append({"role": "assistant", "content": r.content})
        results = []
        for b in r.content:
            if b.type != "tool_use":
                continue
            usage.tool_calls.append(b.name)
            if b.name == "submit_answer":
                return dict(b.input)
            out, err = run_tool(tools, b.name, b.input or {})
            results.append({"type": "tool_result", "tool_use_id": b.id, "content": out, "is_error": err})
        messages.append({"role": "user", "content": results})
    return {"value": None, "explanation": "turn limit reached"}


def main() -> None:
    ap = argparse.ArgumentParser(description="Ask the portfolio agent a question.")
    ap.add_argument("question")
    ap.add_argument("--workbook", default="examples/example_portfolio.xlsx")
    ap.add_argument("--model", default=DEFAULT_MODEL, choices=MODELS)
    a = ap.parse_args()
    usage = Usage()
    out = ask(make_client(), PortfolioTools(a.workbook), a.question, a.model, structured=False, usage=usage)
    print(out["text"])
    print(f"\n[{len(usage.tool_calls)} tool calls, ${usage.cost_usd(a.model):.4f}]")


if __name__ == "__main__":
    main()

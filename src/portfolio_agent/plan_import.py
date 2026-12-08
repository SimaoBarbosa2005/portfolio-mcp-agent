"""Builds a template workbook from a simple allocation sheet: a header row with a "%" column
and a ticker column, one row per bucket ("KO.US / MSFT.US" means two stocks in one bucket).

    python -m portfolio_agent.plan_import my_plan.xlsx --sheet "Allocation" --out portfolio.xlsx
"""
from __future__ import annotations

import argparse
from pathlib import Path

import openpyxl

# Broker suffix -> Yahoo Finance suffix
SUFFIXES = {".US": "", ".DE": ".DE", ".NL": ".AS", ".FR": ".PA", ".UK": ".L"}
CURRENCY = {".US": "USD", ".UK": "GBP"}


def _yahoo(ticker: str) -> tuple[str, str, str]:
    """XTB-style ticker -> (short ticker, yahoo ticker, currency)."""
    for suffix, yahoo in SUFFIXES.items():
        if ticker.upper().endswith(suffix):
            base = ticker[: -len(suffix)]
            return base, base + yahoo, CURRENCY.get(suffix, "EUR")
    return ticker, ticker, "EUR"


def import_plan(src: Path, sheet: str | None, out: Path) -> Path:
    wb = openpyxl.load_workbook(src, data_only=True)
    ws = wb[sheet] if sheet else wb.active
    rows = list(ws.iter_rows(values_only=True))
    header = [str(h or "").strip().lower() for h in rows[0]]
    pct = header.index("%")
    tick = next(i for i, h in enumerate(header) if "ticker" in h)

    groups, assets = [], []
    for r in rows[1:]:
        if not r[0] or not isinstance(r[pct], (int, float)) or not r[tick]:
            continue
        group = str(r[0]).strip()
        groups.append((group, float(r[pct])))
        for raw in str(r[tick]).split("/"):
            short, yahoo, ccy = _yahoo(raw.strip())
            assets.append((short, short, group, ccy, yahoo, ""))

    out_wb = openpyxl.Workbook()
    g = out_wb.active
    g.title = "Groups"
    g.append(["group", "target_weight"])
    for row in groups:
        g.append(list(row))
    a = out_wb.create_sheet("Assets")
    a.append(["ticker", "name", "group", "currency", "yahoo_ticker", "isin"])
    for row in assets:
        a.append(list(row))
    t = out_wb.create_sheet("Transactions")
    t.append(["date", "ticker", "quantity", "price", "fee"])
    out_wb.save(out)
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("source")
    ap.add_argument("--sheet")
    ap.add_argument("--out", default="portfolio.xlsx")
    a = ap.parse_args()
    print(import_plan(Path(a.source), a.sheet, Path(a.out)))


if __name__ == "__main__":
    main()

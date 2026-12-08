"""Writes examples/example_portfolio.xlsx: a fake 60/25/15 plan with a year of monthly buys."""
from __future__ import annotations

import argparse
from datetime import date
from pathlib import Path

import openpyxl

GROUPS = [("World ETF", 0.60), ("S&P 500 ETF", 0.25), ("Individual stocks", 0.15)]
ASSETS = [
    ("VWCE", "Vanguard FTSE All-World UCITS ETF (Acc)", "World ETF", "EUR", "VWCE.DE", "IE00BK5BQT80"),
    ("SC0J", "Invesco S&P 500 UCITS ETF (Acc)", "S&P 500 ETF", "EUR", "SC0J.DE", "IE00B3YCGJ38"),
    ("MSFT", "Microsoft", "Individual stocks", "USD", "MSFT", "US5949181045"),
    ("KO", "Coca-Cola", "Individual stocks", "USD", "KO", "US1912161007"),
]
# Illustrative prices only, not market data.
START_PRICES = {"VWCE": 135.0, "SC0J": 115.0, "MSFT": 420.0, "KO": 68.0}
MONTHLY_DRIFT = {"VWCE": 0.008, "SC0J": 0.010, "MSFT": 0.012, "KO": 0.003}
EUR_PER_USD = 0.92


def build(path: Path) -> Path:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Groups"
    ws.append(["group", "target_weight"])
    for g in GROUPS:
        ws.append(list(g))

    ws = wb.create_sheet("Assets")
    ws.append(["ticker", "name", "group", "currency", "yahoo_ticker", "isin"])
    for a in ASSETS:
        ws.append(list(a))

    ws = wb.create_sheet("Transactions")
    ws.append(["date", "ticker", "quantity", "price", "fee"])
    # Deliberately off-plan: too much MSFT, too little SC0J, so the drift tools have something to say.
    split = {"VWCE": 0.55, "SC0J": 0.15, "MSFT": 0.22, "KO": 0.08}
    prices = dict(START_PRICES)
    for month in range(12):
        when = date(2026, month + 1, 5)
        cash = 800 if month == 0 else 300
        for ticker, share in split.items():
            price = prices[ticker]
            eur_price = price * (EUR_PER_USD if ticker in ("MSFT", "KO") else 1)
            qty = round(cash * share / eur_price, 4)
            ws.append([when, ticker, qty, round(price, 2), 0])
        prices = {t: p * (1 + MONTHLY_DRIFT[t]) for t, p in prices.items()}

    ws = wb.create_sheet("Prices")
    ws.append(["ticker", "price", "currency", "as_of"])
    for ticker, *_ in ASSETS:
        ccy = "USD" if ticker in ("MSFT", "KO") else "EUR"
        ws.append([ticker, round(prices[ticker], 2), ccy, date(2026, 12, 31)])
    ws.append(["EURUSD", round(1 / EUR_PER_USD, 4), "USD", date(2026, 12, 31)])

    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)
    return path


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="examples/example_portfolio.xlsx")
    print(build(Path(ap.parse_args().out)))


if __name__ == "__main__":
    main()

"""Reads the portfolio workbook (.xlsx).

Template sheets (header row first, column order free, names case-insensitive):
  Groups:        group | target_weight            (0.6 or 60 both mean 60%)
  Assets:        ticker | name | group | currency | yahoo_ticker | isin
  Transactions:  date | ticker | quantity | price | fee
  Prices:        ticker | price | currency | as_of  (optional manual prices)
"""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

import openpyxl

from .models import Asset, Group, Portfolio, Price, Transaction


def _dec(v) -> Decimal:
    if v is None or v == "":
        return Decimal(0)
    return Decimal(str(v).replace(",", ".")) if isinstance(v, str) else Decimal(str(v))


def _date(v) -> date | None:
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    return date.fromisoformat(str(v)) if v else None


def _weight(v) -> Decimal:
    w = _dec(str(v).rstrip("%") if isinstance(v, str) else v)
    return w / 100 if w > 1 else w


def _rows(ws) -> list[dict]:
    rows = ws.iter_rows(values_only=True)
    header = [str(h).strip().lower() if h is not None else "" for h in next(rows, [])]
    out = []
    for r in rows:
        if r and any(v not in (None, "") for v in r):
            out.append({h: v for h, v in zip(header, r) if h})
    return out


def _sheet(wb, name: str):
    for ws in wb.worksheets:
        if ws.title.strip().lower() == name:
            return ws
    return None


def read_portfolio(path: str | Path) -> Portfolio:
    wb = openpyxl.load_workbook(path, data_only=True, read_only=True)
    missing = [s for s in ("groups", "assets") if _sheet(wb, s) is None]
    if missing:
        raise ValueError(f"{path}: missing sheet(s) {', '.join(missing)}. See README for the template.")

    groups = [Group(str(r["group"]).strip(), _weight(r["target_weight"])) for r in _rows(_sheet(wb, "groups"))]
    assets = [
        Asset(
            ticker=str(r["ticker"]).strip(),
            name=str(r.get("name") or r["ticker"]).strip(),
            group=str(r["group"]).strip(),
            currency=str(r.get("currency") or "EUR").strip().upper(),
            yahoo_ticker=str(r.get("yahoo_ticker") or "").strip(),
            isin=str(r.get("isin") or "").strip(),
        )
        for r in _rows(_sheet(wb, "assets"))
    ]
    transactions = []
    if (ws := _sheet(wb, "transactions")) is not None:
        transactions = [
            Transaction(_date(r["date"]), str(r["ticker"]).strip(), _dec(r["quantity"]),
                        _dec(r["price"]), _dec(r.get("fee")))
            for r in _rows(ws)
        ]
    prices = {}
    if (ws := _sheet(wb, "prices")) is not None:
        for r in _rows(ws):
            t = str(r["ticker"]).strip()
            prices[t] = Price(t, _dec(r["price"]), str(r.get("currency") or "EUR").strip().upper(),
                              _date(r.get("as_of")))
    wb.close()
    return Portfolio(groups, assets, transactions, prices)

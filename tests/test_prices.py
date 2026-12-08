from datetime import date

from portfolio_agent.example import build
from portfolio_agent.prices import PriceService
from portfolio_agent.workbook import read_portfolio


class FakeSource:
    name = "fake"

    def __init__(self, fail=()):
        self.calls = 0
        self.fail = set(fail)

    def latest(self, symbol):
        self.calls += 1
        if symbol in self.fail:
            raise LookupError("down")
        return {"VWCE.DE": (100.0, "EUR"), "SC0J.DE": (1000.0, "EUR"), "MSFT": (400.0, "USD"),
                "KO": (60.0, "USD"), "EURUSD=X": (1.25, "USD")}[symbol]

    def monthly_history(self, symbol, start):
        self.calls += 1
        return [(date(2024, 1, 1), 1.0), (date(2024, 2, 1), 1.1)]


def test_live_prices_fx_and_cache(tmp_path):
    p = read_portfolio(build(tmp_path / "ex.xlsx"))
    src = FakeSource()
    svc = PriceService(src, cache_dir=tmp_path)
    q = svc.quotes(p)
    assert float(q.prices["MSFT"].price) == 400.0 and q.sources["MSFT"] == "fake"
    assert q.fx == {"USD": 0.8}
    calls = src.calls
    svc.quotes(p)
    assert src.calls == calls  # served from cache
    assert svc.monthly_history("VWCE.DE", date(2024, 1, 1))[1] == (date(2024, 2, 1), 1.1)


def test_falls_back_to_manual_prices(tmp_path):
    p = read_portfolio(build(tmp_path / "ex.xlsx"))
    q = PriceService(FakeSource(fail={"KO", "EURUSD=X"}), cache_dir=tmp_path).quotes(p)
    assert q.sources["KO"] == "manual" and q.sources["USD"] == "manual"
    assert q.fx["USD"] == round(1 / float(p.manual_prices["EURUSD"].price), 6)
    assert len(q.warnings) == 2


def test_offline_uses_only_manual(tmp_path):
    p = read_portfolio(build(tmp_path / "ex.xlsx"))
    src = FakeSource()
    q = PriceService(src, cache_dir=tmp_path, offline=True).quotes(p)
    assert src.calls == 0 and set(q.sources.values()) == {"manual"}

from types import SimpleNamespace as NS

from portfolio_agent.agent import ask
from portfolio_agent.evaluation import CASES, grade, run
from portfolio_agent.example import build
from portfolio_agent.prices import PriceService
from portfolio_agent.tools import PortfolioTools


class FakeClient:
    """Calls compute_drift, then submits whatever `answer` returns for the question."""

    def __init__(self, answer):
        self.answer = answer
        self.beta = NS(messages=NS(create=self._create))

    def _create(self, messages, **kw):
        u = NS(input_tokens=50, output_tokens=10)
        if len(messages) == 1:
            return NS(stop_reason="tool_use", usage=u,
                      content=[NS(type="tool_use", name="compute_drift", input={}, id="a")])
        assert messages[-1]["content"][0]["is_error"] is False
        return NS(stop_reason="tool_use", usage=u, content=[
            NS(type="tool_use", name="submit_answer", id="b",
               input={"value": self.answer(messages[0]["content"]), "explanation": "x"})])


def tools(tmp_path):
    return PortfolioTools(build(tmp_path / "ex.xlsx"), PriceService(offline=True, cache_dir=tmp_path))


def test_twenty_cases_all_have_expected_answers(tmp_path):
    t = tools(tmp_path)
    assert len(CASES) == 20
    assert all(c.expected(t) is not None for c in CASES)


def test_grading():
    c = CASES[0]
    assert grade(c, 100.0, 100.4) and not grade(c, 100.0, 102) and not grade(c, 100.0, "abc")
    assert grade(CASES[-1], "declined", "Declined ")


def test_perfect_fake_agent_scores_100(tmp_path):
    t = tools(tmp_path)
    expected = {c.question: c.expected(t) for c in CASES}
    report = run(FakeClient(lambda q: expected[q]), t, "claude-haiku-5-5")
    assert report["correct"] == 20 and report["tool_calls"] == 40


def test_ask_returns_submitted_answer(tmp_path):
    out = ask(FakeClient(lambda q: 42), tools(tmp_path), "q", model="claude-opus-5-5")
    assert out["value"] == 42

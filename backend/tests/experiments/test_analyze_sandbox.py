"""analyze: GLM's usual calculation code runs, and every failure says what to change."""

import asyncio
import statistics as stats
from types import SimpleNamespace

import pytest

from app.conversation import reads, tools
from app.errors import Invalid
from app.experiments import sandbox


def run(code, **data):
    return sandbox.analyze(code, data)


def test_math_and_statistics_imports_run_inside_monty():
    assert run("import math\nmath.sqrt(a[0])", a=[4.0])["result"] == 2.0
    stdev = run("from statistics import stdev\nround(stdev(a), 4)", a=[1.0, 2.0, 4.0])
    assert stdev["result"] == 1.5275


@pytest.mark.parametrize("code", ["import os", "from . import x", "import math.os"])
def test_other_imports_stay_blocked(code):
    with pytest.raises(Invalid, match="No imports except math and statistics"):
        run(code)


def test_undefined_names_are_named_instead_of_a_suspension_error():
    # 3100: two analyze calls failed with "suspension limit 0 exceeded".
    with pytest.raises(Invalid) as caught:
        run("mean(closes) - GOOGL[-1]", GOOGL=[1.0, 2.0])
    assert "Undefined: closes, mean" in caught.value.detail
    assert "Variables passed: GOOGL" in caught.value.detail
    assert "suspension" not in caught.value.detail


@pytest.mark.parametrize("code", ["open('/etc/passwd').read()", "globals()"])
def test_host_calls_are_still_refused_with_a_plain_reason(code):
    with pytest.raises(Invalid) as caught:
        run(code)
    assert "does not provide" in caught.value.detail
    assert "suspension" not in caught.value.detail


def test_print_output_and_a_final_assignment_come_back():
    printed = run("print('change', a[-1] / a[0] - 1)", a=[100.0, 110.0])
    assert printed["result"] is None and printed["printed"].startswith("change 0.1")
    assigned = run("r = a[-1] / a[0] - 1\nresult = {'r': round(r, 2)}", a=[1.0, 2.0])
    assert assigned == {"source": "Monty sandbox", "result": {"r": 1.0}}


def test_a_calculation_that_returns_nothing_is_not_an_empty_success():
    with pytest.raises(Invalid, match="returned nothing"):
        run("x = [1]\nx.append(2)")


def call(deps, code, **kwargs):
    return asyncio.run(reads.analyze(SimpleNamespace(deps=deps), code, **kwargs))


def test_fetched_series_are_used_by_name_without_listing_them():
    deps = reads.Deps("q", series={"GOOGL": [100.0, 125.5], "s__GSPC": [10.0, 11.0]})
    both = call(deps, "[round(GOOGL[-1] / GOOGL[0] - 1, 3), s__GSPC[-1]]")
    assert both["result"] == [0.255, 11.0]
    # A ticker in series means its series name.
    assert call(deps, "s__GSPC[0]", series=["^GSPC"])["result"] == 10.0
    # Data passed under a series name wins over the fetched series.
    assert call(deps, "GOOGL[0]", data={"GOOGL": [1.0]})["result"] == 1.0


def test_pasted_prices_are_refused_with_the_names_to_use():
    deps = reads.Deps("q", series={"GOOGL": [float(n) for n in range(50)]})
    typed = ", ".join(f"{n}.25" for n in range(50))
    refused = call(deps, f"p = [{typed}]\np[-1] / p[0]")
    assert refused["error"] == "invalid" and "variables: GOOGL" in refused["detail"]
    assert deps.calls == 0


def test_price_history_names_its_variable_and_keeps_the_closes(monkeypatch):
    closes = [101.123456789, 102.5]
    monkeypatch.setattr(
        tools,
        "price_history",
        lambda symbol, days, source: {
            "symbol": symbol,
            "source": "fixture",
            "seriesName": tools.series_name(symbol),
            "closes": closes,
        },
    )
    deps = reads.Deps("q")
    data = asyncio.run(reads.price_history(SimpleNamespace(deps=deps), "^GSPC"))
    assert data["closes"] == closes and deps.series == {"s__GSPC": closes}
    assert "variable s__GSPC" in data["analyze"]
    assert "series=['s__GSPC']" in data["analyze"]


X = [1.0, 2.0, 4.0, 3.0, 5.0]
Y = [2.0, 1.0, 5.0, 4.0, 6.0]


@pytest.mark.parametrize(
    "code",
    [
        # 3100: statistics.correlation raised AttributeError in Monty.
        "import statistics\nstatistics.correlation(a, b)",
        "import statistics as st\nst.correlation(a, b)",
        "from statistics import correlation as c, mean\nc(a, b)",
        "import statistics\nstatistics.correlation(a, b, method='linear')",
    ],
)
def test_statistics_correlation_matches_cpython(code):
    assert run(code, a=X, b=Y)["result"] == pytest.approx(stats.correlation(X, Y))


def test_other_statistics_functions_are_untouched():
    assert run("from statistics import mean\nmean(b)", b=Y)["result"] == stats.mean(Y)
    with pytest.raises(Invalid, match="no attribute 'covariance'"):
        run("import statistics\nstatistics.covariance(a, b)", a=X, b=Y)


@pytest.mark.parametrize(
    "call,reason",
    [
        ("a, b[:3]", "same length"),
        # The float mean of 0.1s leaves noise; equal values are caught exactly.
        ("a[:3], [0.1, 0.1, 0.1]", "one is constant"),
        ("[1.0], [2.0]", "at least two points"),
        ("a, [1.0, 2.0, float('nan'), 3.0, 4.0]", "finite numbers"),
        ("a, ['1'] * 5", "needs numbers"),
        ("a, b, method='ranked'", "linear' only"),
    ],
)
def test_bad_correlation_inputs_are_refused_as_invalid(call, reason):
    with pytest.raises(Invalid, match=reason):
        run(f"import statistics\nstatistics.correlation({call})", a=X, b=Y)

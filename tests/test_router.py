"""Router tests (no model calls). Run: python3 -m pytest tests/test_router.py -q  (or python3 tests/test_router.py)"""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from lamuir_router import QFBENCH_TASKS  # noqa: E402  (None when unset)
from lamuir_router import build as B  # noqa: E402
from lamuir_router import route as R  # noqa: E402
from lamuir_router import runs as RU  # noqa: E402

HAVE_QFBENCH = bool(QFBENCH_TASKS) and os.path.isdir(QFBENCH_TASKS)
STORE = os.path.join(tempfile.mkdtemp(), "router.db")
B.build(store=STORE, verbose=False, task_hashes=HAVE_QFBENCH)


def task(name):
    """A real QF-Bench task folder; the test is skipped when QFBENCH_TASKS is unset or missing."""
    if not HAVE_QFBENCH:
        raise unittest.SkipTest("needs a QF-Bench checkout: set QFBENCH_TASKS to its tasks/ folder")
    return os.path.join(QFBENCH_TASKS, name)


def decisions(r, method):
    return {d["param"]: d for d in r["decisions"][method]}


def test_build_counts_and_hashes():
    rep = B.build(store=STORE, verbose=False, task_hashes=HAVE_QFBENCH)
    assert rep["cards"] == 216 and rep["missing_refs"] == []   # v20114 qfref: 216 cards (v20113 added portfolio_sorts)
    for k in ("REQUIRES_PARAMETER", "IMPLEMENTED_BY", "VALIDATED_BY", "ON_FAIL", "REQUIRES"):
        assert rep["counts"].get(k, 0) > 0, k
    assert rep["counts"].get("SUPERSEDES", 0) == 0   # all automatic replacements were withdrawn (supersedes audit)


def test_phrase_match_keeps_punctuation():
    assert R.phrase_rx("10-K").search("Read the 10-K filing")
    assert not R.phrase_rx("10-K").search("N = 10, K = number of factors")
    assert R.phrase_rx("GARCH(1,1)").search("fit a GARCH(1,1) model")


PK = {p["id"]: p for p in B.load_packages()[0]["packages"]}
PM = {p["method"]: p for p in B.load_packages()[0]["packages"]}   # by method card id


def gather(pkg, param, text, extra=()):
    d = next(d for d in PK[pkg]["requires_parameter"] if d["param"] == param)
    return R.gather(param, d["rules"], [("instruction.md", text), *extra], d.get("from_fields", []))


def quotes(d):
    return " | ".join(ev["sentence"] for ev in d["evidence"])


def fake_task(text, data=None):
    d = tempfile.mkdtemp()
    with open(os.path.join(d, "instruction.md"), "w") as f:
        f.write(text)
    for name, body in (data or {}).items():
        os.makedirs(os.path.join(d, "environment", "data"), exist_ok=True)
        with open(os.path.join(d, "environment", "data", name), "w") as f:
            f.write(body)
    return d


def test_wording_never_becomes_a_value():
    """The package lists the parameters and quotes the task; only declared parameter-file fields fill a value."""
    for t in ("cta-basel-capital", "evt-pot-var", "dcc-garch-portfolio-var", "standard-var-methods"):
        r = R.route(task(t), STORE)
        for m, ds in r["decisions"].items():
            for d in ds:
                assert d["status"] != "filled" or d["source"]["key"], (t, d)
    r = R.route(task("cta-basel-capital"), STORE)
    assert "fit_garch11(r, mean=<mean>, scale=<scale>)" in r["packages_text"]
    d = decisions(r, "garch_fit_algorithm")
    assert "do not rescale the returns to percent" in quotes(d["scale"]) and "no mean term" in quotes(d["mean"])


def test_evt_quotes_both_scopes_and_fills_alpha_from_the_parameter_file():
    r = R.route(task("evt-pot-var"), STORE)
    assert r["chosen"] == ["method_evt_pot_tail_risk", "method_var_backtest_coverage", "garch_fit_algorithm"]
    vb, g = decisions(r, "method_var_backtest_coverage"), decisions(r, "garch_fit_algorithm")
    # backtest_level = 0.99 is a confidence level; alpha is the tail probability: converted as declared
    assert vb["alpha"]["status"] == "filled" and vb["alpha"]["value"] == 0.01
    assert "backtest_level = 0.99, so 1 - 0.99 = 0.01" in vb["alpha"]["derivation"]
    assert "conditional_coverage(v, alpha=0.01)" in r["packages_text"]
    assert vb["strict"]["status"] == "evidence" and "strict=<strict>" in r["packages_text"]
    assert "backtest violations use strict greater than" in quotes(vb["strict"])
    assert {ev["scope"] for ev in g["volatility_used"]["evidence"]} == {"in-sample", "forecast"}
    assert len(r["packages_text"]) <= R.BUDGET_CHARS


def test_every_named_method_is_a_candidate_and_priority_only_orders():
    r = R.route(fake_task("Parse the Form 4 filings in /app/data. Separately, run a Kupiec test on the VaR forecasts."), STORE)
    assert set(r["chosen"]) == {"filing_state_and_context", "method_var_backtest_coverage"}
    assert len(r["chosen"]) <= R.MAX_CANDIDATES


def test_negated_trigger_is_not_a_candidate():
    r = R.route(fake_task("Do not fit GARCH; use historical simulation to compute the 99% VaR."), STORE)
    assert "garch_fit_algorithm" not in r["chosen"] and r["negated_hits"]
    r = R.route(fake_task("Fit a GARCH(1,1) to the returns and forecast volatility."), STORE)
    assert r["chosen"] == ["garch_fit_algorithm"]


def test_hyphen_does_not_match_a_space():
    assert not R.phrase_rx("10-K").search("report the mean across the 10 k values")
    assert R.route(task("smith-tail-index"), STORE)["chosen"] == ["method_evt_pot_tail_risk"]


def test_linked_method_says_what_it_provides_and_when_it_is_not_needed():
    r = R.route(fake_task("z.csv holds standardized residuals from univariate fits for five assets. Estimate a scalar DCC(1,1) on them."), STORE)
    assert r["chosen"] == ["method_dcc_garch"] and r["sub_methods"] == ["garch_fit_algorithm"]
    assert ("Linked from [1]: provides standardized residuals and conditional volatilities per asset; needed only if "
            "the task does not provide the standardized residuals; if it does, use them and do not refit.") in r["packages_text"]


def test_calls_carry_their_input_contract_and_failures_their_kind():
    t = R.route(task("evt-pot-var"), STORE)["packages_text"]
    assert "  inputs: loss and VaR in the same units and aligned on the same forecast days" in t
    assert "for an expanding window, refit fit_garch11 on each growing sample instead" in t
    assert 'if it reports "outside the parameter space" (must fix)' in t
    assert 'if it reports "check units" (diagnostic)' in t
    assert "loss=-returns" not in t


def test_a_ban_must_target_the_method():
    assert R.route(fake_task("Do not demean returns before fitting GARCH(1,1)."), STORE)["chosen"] == ["garch_fit_algorithm"]
    assert R.route(fake_task("Unlike a GARCH model, EWMA uses a fixed decay."), STORE)["chosen"] == ["garch_fit_algorithm"]
    for t in ("Do not fit GARCH.", "Compute it without a GARCH model.", "Use EWMA instead of GARCH."):
        assert "garch_fit_algorithm" not in R.route(fake_task(t), STORE)["chosen"], t


def test_a_banned_method_back_through_a_link_shows_the_ban():
    r = R.route(fake_task("Fit DCC to the supplied standardized residuals from univariate fits. Do not fit GARCH."), STORE)
    assert r["chosen"] == ["method_dcc_garch"] and r["sub_methods"] == ["garch_fit_algorithm"]
    assert 'The task says: "Do not fit GARCH." It is listed only through the link above; follow the task.' in r["packages_text"]


def test_trimming_never_drops_conditions_contracts_failures_or_limits():
    r = R.route(task("evt-pot-var"), STORE)
    pk = PM
    parts = {m: R.method_parts(R.Q(STORE), m, R.task_sources(task("evt-pot-var"))) for m in r["entries"]}
    full = R.render(r["entries"], r["chosen"], {m: ["x"] for m in r["entries"]}, r["links"], parts, pk, detail=2)
    low = R.render(r["entries"], r["chosen"], {m: ["x"] for m in r["entries"]}, r["links"], parts, pk, detail=0)
    for marker in ("When it applies:", "  inputs:", "if it reports", "Limits:", "The calls and check below apply"):
        assert low.count(marker) == full.count(marker) > 0, marker
    assert len(low) < len(full) and "not shown for length" in low


def test_candidates_past_the_limit_are_summarised_not_dropped():
    r = R.route(task("standard-var-methods"), STORE)
    m = r["chosen"][0]
    parts = {m: R.method_parts(R.Q(STORE), m, R.task_sources(task("standard-var-methods"))),
             "filing_state_and_context": R.method_parts(R.Q(STORE), "filing_state_and_context", [])}
    t = R.render([m], [m], {m: ["Kupiec"], "filing_state_and_context": ["Form 4"]}, {}, parts, PM, 2,
                 ["filing_state_and_context"])
    assert "summary only for length (not judged inapplicable" in t and "card `filing_state_and_context` (the task mentions: Form 4)" in t
    r = R.route(fake_task("Compare DCC, EVT, Kupiec coverage and Form 4 filings."), STORE)
    assert "method_var_backtest_coverage" in r["entries"] and "method_var_backtest_coverage" not in r["summarised"]


def test_dcc_optimizer_start_is_not_quoted_as_the_tail_probability():
    d = decisions(R.route(task("dcc-garch-portfolio-var"), STORE), "method_var_backtest_coverage")
    assert d["alpha"]["status"] == "evidence" and "1%" in quotes(d["alpha"]) and "0.05" not in quotes(d["alpha"])


def test_standard_var_valuation_levels_are_not_quoted_for_the_backtest():
    d = decisions(R.route(task("standard-var-methods"), STORE), "method_var_backtest_coverage")
    assert "backtest of the 1-day 99% VaR" in quotes(d["alpha"])
    assert "confidence levels 95% and 99%" not in quotes(d["alpha"])


def test_quotes_are_whole_sentences_so_a_negation_stays_visible():
    d = gather("pkg_garch11", "scale", "Use daily data. Do not use percentage returns. Report omega.")
    assert d["status"] == "evidence" and d["value"] is None
    assert d["evidence"][0]["sentence"] == "Do not use percentage returns."


def test_long_sentence_window_keeps_what_precedes_the_match():
    text = "Do not, under any circumstances and " + "for any of the many reasons listed elsewhere " * 8 + "use percentage returns here."
    q = gather("pkg_garch11", "scale", text)["evidence"][0]["sentence"]
    assert q.endswith("use percentage returns here.") and q.startswith("…") and len(q) < 400


def test_numbers_about_other_quantities_are_not_quoted():
    d = gather("pkg_var_backtest", "alpha", "Use starting values a0 = 0.05 and b0 = 0.93. Backtest the 1% VaR with Kupiec.")
    assert quotes(d) == "Backtest the 1% VaR with Kupiec."
    assert gather("pkg_var_backtest", "alpha", "Work in decimal units (0.012 = 1.2%).")["status"] == "no evidence"


def test_parameter_fields_need_a_declared_meaning_and_conversion():
    f = lambda o: gather("pkg_var_backtest", "alpha", "Run a VaR backtest.", [("data/params.json", json.dumps(o))])
    d = f({"threshold_quantile": 0.95, "backtest_level": 0.99})
    assert d["status"] == "filled" and d["value"] == 0.01
    assert f({"backtest_alpha": 0.05})["value"] == 0.05                    # already a tail probability
    assert f({"backtest_level": 0.3})["status"] != "filled"                # not a confidence level: not converted
    assert f({"var_level": 0.99})["status"] != "filled"                    # undeclared field: never filled


def test_es_condition_is_not_quoted_as_the_violation_rule():
    assert gather("pkg_var_backtest", "strict", "Historical ES is the mean of all losses greater than or equal to the VaR.")["status"] == "no evidence"
    assert "greater than or equal" in quotes(gather("pkg_var_backtest", "strict", "A violation is a loss greater than or equal to VaR."))


def test_no_evidence_is_not_called_unstated():
    r = R.route(task("regime-cta-vol-target"), STORE)
    assert "not stated in the task" not in r["packages_text"]
    assert "the router found no sentence about it" in r["packages_text"]
    assert "mean=<mean>" in r["packages_text"]


def test_gaussian_condition_sits_right_above_the_calls():
    r = R.route(fake_task("Fit a GARCH(1,1) with Student-t innovations to the daily returns."), STORE)
    lines = r["packages_text"].split("\n")
    i = next(i for i, l in enumerate(lines) if l.startswith("Call: fit = fit_garch11"))
    assert "only if the task's GARCH uses normal (Gaussian) innovations" in lines[i - 1]
    assert "Student-t innovations" in quotes(decisions(r, "garch_fit_algorithm")["innovations"])


def test_route_carries_manifest_task_hash_and_text_hash():
    r = R.route(task("cta-basel-capital"), STORE)
    assert "qfref/entries/graph_packages.json" in r["manifest"] and "qfref/garch11.py" in r["manifest"]
    assert "qfref/_trace.py" in r["manifest"] and "qfref/entries/index.json" in r["manifest"]
    assert r["task_statement_sha16"] == R.sha16(open(os.path.join(task("cta-basel-capital"), "instruction.md"), "rb").read())
    assert r["route_hash"] == R.sha16(r["packages_text"].encode())


def test_stale_store_refuses_to_route():
    import shutil
    from lamuir_router import QFREF
    q = os.path.join(tempfile.mkdtemp(), "qfref")
    shutil.copytree(QFREF, q, ignore=shutil.ignore_patterns("__pycache__"), copy_function=shutil.copyfile)   # the frozen copy is read-only; the temp copy must be writable
    st = os.path.join(tempfile.mkdtemp(), "router.db")
    B.build(store=st, qfref=q, verbose=False, task_hashes=HAVE_QFBENCH)
    assert R.route(task("cta-basel-capital"), st)["primary"] == "garch_fit_algorithm"
    with open(os.path.join(q, "qfref", "garch11.py"), "a") as f:
        f.write("\n# edited after the build\n")
    try:
        R.route(task("cta-basel-capital"), st)
        raise AssertionError("routed with a stale store")
    except SystemExit as exc:
        assert "out of date" in str(exc)


def test_unrelated_task_gets_no_package():
    r = R.route(task("fama-french-factor-model-new"), STORE)
    assert r["primary"] is None and r["packages_text"] == ""


def test_every_route_query_is_logged():
    r = R.route(task("dcc-garch-portfolio-var"), STORE)
    assert all(c["cypher"].startswith("MATCH") for c in r["cypher"])
    assert any("REQUIRES*1..2" in c["cypher"] for c in r["cypher"])


def test_reference_needs_the_qfref_module():
    run = {"route": None, "calls": None, "cells": [
        {"i": 1, "code": "for k, v in d.items():\n    pass\nv = violations(x)"},          # own functions: not references
        {"i": 2, "code": "from qfref.garch11 import fit_garch11\nfit = fit_garch11(r, mean='Zero', scale=1)"}]}
    sids = {"qfref.eightk.items", "qfref.var_backtest.violations", "qfref.garch11.fit_garch11"}
    refs = {(rel, n) for rel, n, _ in RU.evidence_edges(run, sids)}
    assert refs == {("REFERENCED", "qfref.garch11.fit_garch11")}


ROUTE = {"primary": "garch_fit_algorithm", "route_hash": "abc", "retrieved": ["garch_fit_algorithm"],
         "entries": ["garch_fit_algorithm"], "parts": {"garch_fit_algorithm": {"entry": [{"id": "qfref.garch11.fit_garch11"}], "checks": []}}}


def rels(run):
    return {(rel, n) for rel, n, _ in RU.evidence_edges({"cells": [], "calls": None, **run}, set())}


def test_injected_needs_the_solver_record():
    accepted = rels({"route": ROUTE, "route_status": {"accepted": True, "route_hash": "abc"}})
    assert ("INJECTED", "garch_fit_algorithm") in accepted and ("PREPARED", "garch_fit_algorithm") in accepted
    for run in ({"route": ROUTE, "route_status": {"accepted": False, "route_hash": "abc", "problems": ["changed x"]}},
                {"route": ROUTE, "route_status": None},                                   # no solver record
                {"route": ROUTE, "route_status": None, "kind": "route-only"},             # offline route
                {"route": ROUTE, "route_status": {"accepted": True, "route_hash": "other"}}):  # another route
        got = rels(run)
        assert ("PREPARED", "garch_fit_algorithm") in got and not any(r == "INJECTED" for r, _ in got), run
    assert RU.route_state({"route": ROUTE, "route_status": None, "kind": "route-only"}) == "offline (not run)"


def test_call_log_gives_executed_and_full_check_history():
    sid = "qfref.garch11.check_garch_fit"
    run = {"route": None, "cells": [], "calls": [
        {"fn": "qfref.garch11.fit_garch11", "ok": True},
        {"fn": sid, "ok": True, "result": {"errors": 1, "warnings": 0, "first_error": "outside"}},
        {"fn": sid, "ok": True, "result": {"errors": 0, "warnings": 2, "first_error": ""}},
        {"fn": sid, "ok": False, "exc": "ValueError"}]}
    e = {(rel, n): p for rel, n, p in RU.evidence_edges(run, {"qfref.garch11.fit_garch11", sid})}
    assert ("EXECUTED", "qfref.garch11.fit_garch11") in e
    chk = e[("CHECKED", sid)]
    assert [c["status"] for c in json.loads(chk["history"])] == ["errors", "warnings", "exception"]
    assert chk["last_status"] == "exception" and chk["msg"] == "ValueError"   # a raise after a clean call is not green
    assert e[("EXECUTED", sid)]["raised"] == 1


def test_missing_grade_is_not_a_fail():
    d = tempfile.mkdtemp()
    json.dump({"task": "x"}, open(os.path.join(d, "result.json"), "w"))
    assert RU.read_run(d, "r")["passed"] is None


class RouterTests(unittest.TestCase):
    """So `python3 -m unittest discover -s tests` (make test) runs the functions above."""


for _n, _f in list(globals().items()):
    if _n.startswith("test_") and callable(_f):
        setattr(RouterTests, _n, staticmethod(_f))


if __name__ == "__main__":
    fails = 0
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            try:
                fn()
                print("ok  ", name)
            except unittest.SkipTest as exc:
                print("skip", name, exc)
            except AssertionError as exc:
                fails += 1
                print("FAIL", name, exc)
    sys.exit(1 if fails else 0)

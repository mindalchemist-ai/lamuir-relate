#!/usr/bin/env python3
"""Robustness probes for the router on synthetic tasks (no model calls). Exit status 1 if a required behaviour fails.

The 86 QF-Bench tasks are the development set: the rules were written on them, so passing them says nothing about
new wording. These probes check routing *behaviour* under changes a new task could bring: negation, two independent
sub-tasks, an intermediate result the task provides, other units, another distribution, another window type, a task
outside the graph, renamed parameter fields, reworded phrases, bans that target a step rather than the method, and
candidates beyond the full-package limit. Written by the same developer as the router, so they are a regression set
for stated behaviour, not a measure of accuracy on unseen tasks. They check the router only, not whether a model
then solves the task. Cases marked 'known_limit' are reported, not failed: they document what the router does not do.

  python3 eval/router/robustness.py
"""
import json
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))
from lamuir_router.route import route  # noqa: E402

GARCH, EVT, BT, DCC, FIL = ("garch_fit_algorithm", "method_evt_pot_tail_risk", "method_var_backtest_coverage",
                            "method_dcc_garch", "filing_state_and_context")

CASES = [
    {"name": "negated method is not a candidate",
     "text": "Do not fit GARCH; use historical simulation only to compute the 99% VaR of the portfolio.",
     "exclude": [GARCH]},
    {"name": "negated method, other wording",
     "text": "Compute rolling volatility without a GARCH model, using a 60-day standard deviation.",
     "exclude": [GARCH]},
    {"name": "two independent sub-tasks both get a package",
     "text": "Parse the Form 4 filings in /app/data to get insider sales. Separately, run a Kupiec test on the "
             "VaR forecasts in var.csv and report the p-value.",
     "include": [FIL, BT]},
    {"name": "provided standardized residuals: no unconditional GARCH refit",
     "text": "The file z.csv holds standardized residuals from univariate GARCH fits for five assets. Estimate a scalar "
             "DCC(1,1) on them and report a and b.",
     "include": [DCC],
     "text_if": {GARCH: "if it does, use them and do not refit"}},
    {"name": "dollar P&L: no hidden return-to-loss conversion",
     "text": "pnl.csv has daily P&L in dollars and var.csv the 99% VaR in dollars. Count the VaR violations and run "
             "the Kupiec and Christoffersen conditional coverage tests.",
     "include": [BT], "must_text": ["P&L or losses given directly"], "must_not_text": ["loss=-returns"]},
    {"name": "Student-t innovations: the Gaussian-only condition sits right above the calls",
     "text": "Fit a GARCH(1,1) with Student-t innovations to daily returns and forecast tomorrow's volatility.",
     "include": [GARCH], "line_before_call": "only if the task's GARCH uses normal (Gaussian) innovations"},
    {"name": "expanding window: the fixed-window function is limited explicitly",
     "text": "Produce one-step-ahead GARCH(1,1) volatility forecasts out of sample with an expanding window.",
     "include": [GARCH], "text_if_call": {"rolling_garch11_forecasts": "fixed-length rolling window"}},
    {"name": "outside the graph: no package, the agent keeps its usual reference",
     "text": "Price an American put with a 500-step Cox-Ross-Rubinstein binomial tree and report the early exercise boundary.",
     "none": True},
    {"name": "numbers that look like a filing name are not one",
     "text": "Compute the Hill estimator for k = 10, 20, 50 and report the mean across the 10 k values.",
     "exclude": [FIL]},
    {"name": "renamed parameter field is not converted",
     "text": "Backtest the VaR forecasts with the Kupiec test.",
     "data": {"params.json": json.dumps({"var_confidence": 0.99})},
     "include": [BT], "not_filled": [(BT, "alpha")]},
    {"name": "declared parameter field is converted",
     "text": "Backtest the VaR forecasts with the Kupiec test.",
     "data": {"params.json": json.dumps({"backtest_level": 0.975})},
     "include": [BT], "filled": [(BT, "alpha", 0.025)]},
    {"name": "reworded method name (no trigger phrase)", "known_limit": True,
     "text": "Estimate a generalized autoregressive conditional heteroskedasticity model of order one and one.",
     "include": [GARCH]},
    {"name": "contrast is not a ban: the candidate stays and the model decides",
     "text": "Unlike a GARCH model, the EWMA estimator uses a fixed decay of 0.94; compute the EWMA volatility.",
     "include": [GARCH]},
    {"name": "a banned preprocessing step does not ban the method",
     "text": "Do not demean returns before fitting GARCH(1,1); report omega, alpha and beta.",
     "include": [GARCH]},
    {"name": "a banned method that returns through a link carries the task's sentence",
     "text": "Fit DCC to the supplied standardized residuals from univariate fits. Do not fit GARCH.",
     "include": [DCC], "not_chosen": [GARCH],
     "text_if": {GARCH: 'The task says: "Do not fit GARCH."'}},
    {"name": "a candidate past the full-package limit that another candidate needs is not cut off",
     "text": "Compare DCC, EVT, Kupiec coverage and Form 4 filings.",
     "include": [DCC, EVT, FIL, BT]},
]


def fake_task(text, data=None):
    d = tempfile.mkdtemp()
    with open(os.path.join(d, "instruction.md"), "w") as f:
        f.write(text)
    for name, body in (data or {}).items():
        os.makedirs(os.path.join(d, "environment", "data"), exist_ok=True)
        with open(os.path.join(d, "environment", "data", name), "w") as f:
            f.write(body)
    return d


def check(case, r):
    got = set(r["entries"])
    text = r["packages_text"]
    errs = []
    if case.get("none") and r["primary"]:
        errs.append(f"expected no package, got {sorted(got)}")
    errs += [f"missing {m}" for m in case.get("include", []) if m not in got]
    errs += [f"unexpected {m}" for m in case.get("exclude", []) if m in got]
    errs += [f"{m} is a candidate" for m in case.get("not_chosen", []) if m in r["chosen"]]
    errs += [f"text lacks {t!r}" for t in case.get("must_text", []) if t not in text]
    errs += [f"text has {t!r}" for t in case.get("must_not_text", []) if t in text]
    for m, t in case.get("text_if", {}).items():
        if m in got and t not in text:
            errs.append(f"{m} linked without the condition {t!r}")
    for call, t in case.get("text_if_call", {}).items():
        if call in text and t not in text:
            errs.append(f"{call} offered without {t!r}")
    if case.get("line_before_call"):
        lines = text.split("\n")
        i = next((i for i, l in enumerate(lines) if l.startswith("Call: fit = fit_garch11")), None)
        if i is None or case["line_before_call"] not in lines[i - 1]:
            errs.append("the condition is not on the line right above the calls")
    dec = {(m, d["param"]): d for m, ds in r["decisions"].items() for d in ds}
    for m, p in case.get("not_filled", []):
        if dec.get((m, p), {}).get("status") == "filled":
            errs.append(f"{m}.{p} filled from an undeclared field")
    for m, p, v in case.get("filled", []):
        d = dec.get((m, p), {})
        if d.get("status") != "filled" or d.get("value") != v:
            errs.append(f"{m}.{p}: want filled {v}, got {d.get('status')} {d.get('value')}")
    return errs


def main():
    fails, limits, ok = 0, 0, 0
    results = []
    for case in CASES:
        r = route(fake_task(case["text"], case.get("data")))
        errs = check(case, r)
        tag = "OK   " if not errs else ("LIMIT" if case.get("known_limit") else "FAIL ")
        fails += bool(errs) and not case.get("known_limit")
        limits += bool(errs) and bool(case.get("known_limit"))
        ok += not errs
        print(f"{tag} {case['name']}: {sorted(r['entries'])}" + "".join(f"\n        {e}" for e in errs))
        results.append({"case": case["name"], "known_limit": bool(case.get("known_limit")), "ok": not errs,
                        "errors": errs, "entries": r["entries"], "negated_hits": r["negated_hits"]})
    json.dump(results, open(os.path.join(HERE, "robustness_results.json"), "w"), indent=1)
    print(f"{len(CASES)} probes: {ok} behave as expected, {limits} known limits (reported, not counted as failures), "
          f"{fails} failed")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())

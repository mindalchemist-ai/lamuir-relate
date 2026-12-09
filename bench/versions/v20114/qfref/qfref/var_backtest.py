"""VaR backtests: violations, Kupiec unconditional coverage, Christoffersen independence and
conditional coverage.

General method (Kupiec 1995; Christoffersen 1998), not tied to any task. What it guards against:
  * pandas alignment: slicing a Series as v[:-1] and v[1:] keeps the labels, so comparing the two
    pairs each day with itself and the transition counts are wrong. Everything here runs on plain
    numpy arrays; Series inputs must share one index and are converted first.
  * 0 * ln 0: taken as 0 (scipy.special.xlogy), so no-violation and all-violation samples stay finite.
  * the violation rule (strict or not, return vs loss sign) is a REQUIRED choice: the task states it.

Usage
-----
    v = violations(loss=-returns, var=var_forecast, strict=True)   # VaR as a positive loss
    res = conditional_coverage(v, alpha=0.01)
    res["lr_uc"], res["p_uc"], res["lr_ind"], res["lr_cc"], res["p_cc"], res["counts"]
    assert not check_backtest(res, v)

Run this file to execute the self-test.
"""
from __future__ import annotations

import numpy as np
from scipy import stats
from scipy.special import xlogy


def _aligned_arrays(*xs):
    """Plain float arrays of one length; pandas inputs must share one index (no silent alignment)."""
    idx = [x.index for x in xs if hasattr(x, "iloc")]  # pandas objects only (a list also has .index)
    for i in idx[1:]:
        if not i.equals(idx[0]):
            raise ValueError("pandas inputs have different indexes; align them explicitly first")
    arrs = [np.asarray(x, dtype=float).ravel() if np.ndim(x) else np.asarray(x, dtype=float) for x in xs]
    n = {a.size for a in arrs if a.ndim}
    if len(n) > 1:
        raise ValueError(f"inputs have different lengths: {sorted(n)}")
    return arrs


def violations(loss, var, *, strict: bool) -> np.ndarray:
    """Boolean violation indicator. `loss` and `var` are both positive-loss quantities (loss = -return).
    strict=True: violation when loss > VaR; strict=False: loss >= VaR. NaN rows raise: drop them
    explicitly (and the matching VaR rows) before testing."""
    loss, var = _aligned_arrays(loss, var)
    var = np.broadcast_to(var, loss.shape)
    if not (np.all(np.isfinite(loss)) and np.all(np.isfinite(var))):
        raise ValueError("NaN or inf in losses or VaR; drop the rows without a forecast explicitly")
    return loss > var if strict else loss >= var


def _as_indicator(v) -> np.ndarray:
    (a,) = _aligned_arrays(v)
    if a.ndim != 1 or a.size < 2 or not np.all(np.isin(a, (0.0, 1.0))):
        raise ValueError("violations must be a 1-D 0/1 (or boolean) series with at least 2 observations")
    return a.astype(int)


def kupiec(v, alpha: float) -> dict:
    """Unconditional coverage (proportion of failures). LR ~ chi2(1) under H0: rate = alpha."""
    if not 0 < alpha < 1:
        raise ValueError("alpha is the expected violation rate, e.g. 0.01 for 99% VaR")
    a = _as_indicator(v)
    T, x = a.size, int(a.sum())
    pi = x / T
    ll0 = xlogy(x, alpha) + xlogy(T - x, 1 - alpha)
    ll1 = xlogy(x, pi) + xlogy(T - x, 1 - pi)
    lr = float(-2 * (ll0 - ll1))
    return {"T": T, "violations": x, "rate": pi, "expected_rate": alpha, "lr_uc": lr,
            "p_uc": float(stats.chi2.sf(lr, 1))}


def transition_counts(v) -> dict:
    """n_ij = number of days t >= 1 with (v[t-1], v[t]) = (i, j), on positions, never labels."""
    a = _as_indicator(v)
    prev, cur = a[:-1], a[1:]
    return {"n00": int(np.sum((prev == 0) & (cur == 0))), "n01": int(np.sum((prev == 0) & (cur == 1))),
            "n10": int(np.sum((prev == 1) & (cur == 0))), "n11": int(np.sum((prev == 1) & (cur == 1)))}


def christoffersen_independence(v) -> dict:
    """First-order Markov independence test on the transition counts. LR ~ chi2(1)."""
    c = transition_counts(v)
    n00, n01, n10, n11 = c["n00"], c["n01"], c["n10"], c["n11"]
    pi01 = n01 / (n00 + n01) if n00 + n01 else 0.0
    pi11 = n11 / (n10 + n11) if n10 + n11 else 0.0
    pi = (n01 + n11) / (n00 + n01 + n10 + n11)
    ll_ind = xlogy(n00, 1 - pi01) + xlogy(n01, pi01) + xlogy(n10, 1 - pi11) + xlogy(n11, pi11)
    ll_null = xlogy(n00 + n10, 1 - pi) + xlogy(n01 + n11, pi)
    lr = float(max(0.0, -2 * (ll_null - ll_ind)))  # clip -1e-15 rounding only; the LR is >= 0 by construction
    return {"counts": c, "pi01": pi01, "pi11": pi11, "pi": pi, "lr_ind": lr, "p_ind": float(stats.chi2.sf(lr, 1))}


def conditional_coverage(v, alpha: float) -> dict:
    """LR_cc = LR_uc + LR_ind ~ chi2(2). Note: LR_uc uses all T days, LR_ind the T-1 transitions,
    the usual textbook convention; follow the task if it states another."""
    uc, ind = kupiec(v, alpha), christoffersen_independence(v)
    lr_cc = uc["lr_uc"] + ind["lr_ind"]
    return {**uc, **ind, "lr_cc": lr_cc, "p_cc": float(stats.chi2.sf(lr_cc, 2))}


def check_backtest(res: dict, v) -> list[str]:
    """Internal consistency of a backtest result (yours or this module's). Empty list = consistent."""
    a = _as_indicator(v)
    out = []
    c = res.get("counts")
    if c is not None:
        if sum(c.values()) != a.size - 1:
            out.append(f"transition counts sum to {sum(c.values())}, expected T-1 = {a.size - 1}")
        if c != transition_counts(a):
            out.append(f"transition counts {c} differ from the positional counts {transition_counts(a)} "
                       "(pandas label alignment?)")
        if c["n01"] + c["n11"] != int(a[1:].sum()):
            out.append("n01 + n11 must equal the number of violations after the first day")
    for k in ("lr_uc", "lr_ind", "lr_cc"):
        if k in res and not (np.isfinite(res[k]) and res[k] >= -1e-9):
            out.append(f"{k} = {res[k]} is not a finite non-negative statistic")
    for k in ("p_uc", "p_ind", "p_cc"):
        if k in res and not 0 <= res[k] <= 1:
            out.append(f"{k} = {res[k]} is not a probability")
    if all(k in res for k in ("lr_uc", "lr_ind", "lr_cc")) and abs(res["lr_cc"] - res["lr_uc"] - res["lr_ind"]) > 1e-9:
        out.append("lr_cc must equal lr_uc + lr_ind")
    if "violations" in res and res["violations"] != int(a.sum()):
        out.append(f"violation count {res['violations']} differs from the indicator sum {int(a.sum())}")
    if "lr_ind" in res and res["lr_ind"] > 2 * a.size * np.log(2) + 1e-9:
        out.append(f"lr_ind = {res['lr_ind']:.3g} exceeds its maximum possible value for T = {a.size}")
    return out


# ----------------------------------------------------------------------------- self-test
def _loop_reference(v, alpha):
    # independent formulation: Bernoulli / Markov log-likelihoods built observation by observation
    v = [int(x) for x in v]
    T, x = len(v), sum(v)
    pi = x / T
    L = lambda p, k: 0.0 if k == 0 else k * np.log(p)
    lr_uc = -2 * ((L(alpha, x) + L(1 - alpha, T - x)) - (L(pi, x) + L(1 - pi, T - x)))
    n = {(i, j): 0 for i in (0, 1) for j in (0, 1)}
    for t in range(1, T):
        n[(v[t - 1], v[t])] += 1
    p01 = n[0, 1] / max(1, n[0, 0] + n[0, 1])
    p11 = n[1, 1] / max(1, n[1, 0] + n[1, 1])
    p = (n[0, 1] + n[1, 1]) / (T - 1)
    ll1 = L(1 - p01, n[0, 0]) + L(p01, n[0, 1]) + L(1 - p11, n[1, 0]) + L(p11, n[1, 1])
    ll0 = L(1 - p, n[0, 0] + n[1, 0]) + L(p, n[0, 1] + n[1, 1])
    return lr_uc, -2 * (ll0 - ll1)



# v20110: record calls for the graph router (see _trace.py); behaviour is unchanged.
try:
    from qfref._trace import traced as _traced
except ImportError:  # run as a plain script
    _traced = None
if _traced is not None:
    violations = _traced(violations)
    kupiec = _traced(kupiec)
    christoffersen_independence = _traced(christoffersen_independence)
    conditional_coverage = _traced(conditional_coverage)
    check_backtest = _traced(check_backtest, check=True)

if __name__ == "__main__":
    import pandas as pd

    rng = np.random.default_rng(0)
    # 1. closed form = observation-by-observation likelihoods, including the 0*ln0 edge cases
    cases = [rng.random(500) < 0.02, rng.random(250) < 0.10, np.zeros(300, bool), np.ones(40, bool),
             np.array([0, 0, 1, 1, 0, 0, 0, 1, 0, 0], bool), np.r_[np.zeros(99, bool), True]]
    for v in cases:
        r = conditional_coverage(v, 0.01)
        uc, ind = _loop_reference(v, 0.01)
        assert np.isclose(r["lr_uc"], uc) and np.isclose(r["lr_ind"], ind, atol=1e-12), (r, uc, ind)
        assert not check_backtest(r, v), check_backtest(r, v)
    print("[1] closed form = loop likelihoods on 6 cases (incl. no violations, all violations, last-day only)")

    # 2. the pandas alignment pitfall: label-aligned "transitions" pair each day with itself
    s = pd.Series((rng.random(400) < 0.05).astype(int), index=pd.date_range("2020-01-01", periods=400, freq="B"))
    prev, cur = s[:-1], s[1:]
    wrong_n11 = int(((prev == 1) & (cur == 1)).sum())       # aligned on dates: counts same-day pairs
    right = transition_counts(s)
    assert wrong_n11 != right["n11"] and wrong_n11 == int(s[1:-1].sum())
    wrong = dict(right, n11=wrong_n11)
    assert any("alignment" in m or "sum to" in m for m in check_backtest({"counts": wrong}, s))
    try:
        violations(pd.Series([0.01, 0.03]), pd.Series([0.02, 0.02], index=[5, 6]), strict=True)
        raise SystemExit("misaligned pandas inputs accepted")
    except ValueError:
        pass
    print(f"[2] pandas pitfall reproduced (label-aligned n11 = {wrong_n11}, positional n11 = {right['n11']}); "
          "check_backtest flags it; misaligned Series rejected")

    # 3. violation rule is explicit
    loss, var = np.array([0.01, 0.02, 0.03]), np.array([0.02, 0.02, 0.02])
    assert violations(loss, var, strict=True).tolist() == [False, False, True]
    assert violations(loss, var, strict=False).tolist() == [False, True, True]
    try:
        violations(loss, var)  # type: ignore[call-arg]
        raise SystemExit("strict was not required")
    except TypeError:
        pass
    print("[3] strict / non-strict violation rule must be chosen")

    # 4. size and power by simulation: iid violations reject ~5%; clustered violations are caught
    T, sims, a = 1000, 2000, 0.05
    rej_uc = np.mean([kupiec(rng.random(T) < a, a)["p_uc"] < 0.05 for _ in range(sims)])
    rej_ind = np.mean([christoffersen_independence(rng.random(T) < a)["p_ind"] < 0.05 for _ in range(sims)])
    clustered = np.repeat(rng.random(T // 5) < a, 5)        # violations come in runs of 5
    # the chi2(1) approximation of LR_ind is known to over-reject when violations are few, hence the wider band
    assert 0.03 < rej_uc < 0.075 and 0.02 < rej_ind < 0.10, (rej_uc, rej_ind)
    assert christoffersen_independence(clustered)["p_ind"] < 1e-6
    print(f"[4] size at 5%: Kupiec {rej_uc:.3f}, independence {rej_ind:.3f}; clustered violations rejected")

    # 5. the checker catches impossible statistics
    bad = conditional_coverage(cases[0], 0.01)
    assert check_backtest(dict(bad, lr_ind=344.86 * 10), cases[0])
    assert check_backtest(dict(bad, lr_cc=bad["lr_cc"] + 1), cases[0])
    print("[5] check_backtest flags inconsistent or impossible statistics")
    print("var_backtest self-test passed")

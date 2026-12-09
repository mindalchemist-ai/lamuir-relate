"""GARCH(1,1) with Gaussian innovations: fit, verify, forecast, rolling refit.

General method, not tied to any task.

Computation contract (the same for both engines)
------------------------------------------------
  * The model is fitted to `scale * r`. `scale` is REQUIRED: the task decides it (some tasks ask
    for percent returns, scale=100; others forbid rescaling, scale=1). Results are converted back
    to the units of `r` (omega and variances / scale**2, mu and sigma / scale).
  * `mean` is REQUIRED: "Zero" or "Constant".
  * Objective = arch's: Gaussian log-likelihood; the recursion starts from arch's backcast (weights
    0.94**i over the first min(75, n) squared residuals); conditional variances are kept inside
    arch's loose variance bounds; parameter bounds omega in [1e-8 v, 10 v] (v = mean squared
    residual), alpha, beta in [0, 1], alpha + beta <= 1. Backcast and bounds are computed ONCE
    from the starting residuals (r - sample mean for "Constant") and held fixed, as arch does.
    The self-test checks this objective against arch.fix() to ~1e-9.
  * engine="arch" calls the arch package. engine="numpy" optimizes the same objective with
    scipy, over rescaled parameters (omega / v, mu / sqrt(v)), so raw decimal returns
    (scale=1) are as well conditioned as percent returns; the data are never changed.
    engine="auto" uses arch when it can be imported, otherwise numpy.

Reliability is checked separately from "agrees with arch": every fit carries an optimality
diagnostic (start vs final likelihood, and whether small feasible steps - single parameters and
alpha/beta traded along the alpha+beta=1 edge, at several step sizes - still improve the
likelihood). Finding an improvement proves the fit is not an optimum; finding none is evidence,
not proof. arch itself can stop early, especially at scale=1.

The one-step forecast follows arch's forecast(): it re-initialises the backcast and variance
bounds from the residuals at the final parameters (the fit keeps the starting ones).

Usage
-----
    fit = fit_garch11(r, mean="Zero", scale=100)      # scale and mean as the task says
    report = check_garch_fit(fit, r)                  # {"errors": [...], "warnings": [...]}
    assert not report["errors"], report

Run this file to execute the self-test.
"""
from __future__ import annotations

import numpy as np
from scipy import optimize, signal

_MEANS = ("zero", "constant")


# ----------------------------------------------------------------------------- objective
def _as_array(r) -> np.ndarray:
    x = np.asarray(r, dtype=float)
    if x.ndim != 1:
        raise ValueError(f"returns must be 1-D (one series); got shape {x.shape}")
    if x.size < 30 or not np.all(np.isfinite(x)):
        raise ValueError("need at least 30 finite returns; drop or fill missing values explicitly first")
    return x


def _check_contract(mean: str, scale: float) -> bool:
    if not isinstance(mean, str) or mean.lower() not in _MEANS:
        raise ValueError("mean must be 'Zero' or 'Constant'")
    if not (np.isfinite(scale) and scale > 0):
        raise ValueError("scale must be a positive number (1 = raw units, 100 = percent)")
    return mean.lower() == "constant"


def _ewma(e2: np.ndarray, start: float, lam: float = 0.94) -> np.ndarray:
    # s_t = lam * s_{t-1} + (1 - lam) * e_{t-1}^2, with s_{-1} = e_{-1}^2 = start
    u = (1 - lam) * np.concatenate(([start], e2[:-1]))
    return signal.lfilter([1.0], [1.0, -lam], u, zi=[lam * start])[0]


def objective_setup(x_scaled: np.ndarray, has_mu: bool) -> dict:
    """Fixed pieces of arch's objective, computed once from the starting residuals."""
    e0 = x_scaled - x_scaled.mean() if has_mu else x_scaled
    tau = min(75, e0.size)
    w = 0.94 ** np.arange(tau)
    w /= w.sum()
    backcast = float(np.sum(e0[:tau] ** 2 * w))
    e2 = e0 ** 2
    ew = _ewma(e2, backcast)
    lo, hi = ew / 1e6, ew * 1e6
    var, maxe2 = float(np.var(e0)), float(e2.max())
    lo = np.maximum(lo, var / 1e8)
    hi = np.minimum(np.maximum(hi, 1 + maxe2), 1e7 * (1 + maxe2))
    v = float(np.mean(e2))
    return {"backcast": backcast, "lo": lo, "hi": hi, "v": v, "omega_bounds": (1e-8 * v, 10 * v),
            "mu0": float(x_scaled.mean()) if has_mu else 0.0}


def garch11_variance(omega, alpha, beta, resid, setup) -> np.ndarray:
    """h_t = omega + alpha e_{t-1}^2 + beta h_{t-1}, e_{-1}^2 = h_{-1} = backcast, kept inside the variance bounds."""
    bc = setup["backcast"]
    u = omega + alpha * np.concatenate(([bc], resid[:-1] ** 2))
    h = signal.lfilter([1.0], [1.0, -beta], u, zi=[beta * bc])[0]
    lo, hi = setup["lo"], setup["hi"]
    if np.all((h >= lo) & (h <= hi)):
        return h
    h = np.empty_like(resid)  # a bound binds: exact sequential recursion, same rule as arch
    prev_e2 = prev_h = bc
    for t in range(resid.size):
        s = omega + alpha * prev_e2 + beta * prev_h
        if s < lo[t]:
            s = lo[t]
        elif s > hi[t]:
            s = hi[t] + (np.log(s / hi[t]) if np.isfinite(s) else 1000.0)
        h[t] = s
        prev_e2, prev_h = resid[t] ** 2, s
    return h


def forecast_one_step(params_scaled: dict, x_scaled: np.ndarray) -> float:
    """One-step variance forecast as arch.forecast() computes it: backcast and variance bounds are
    rebuilt from the residuals at the final parameters, the recursion is rerun, and the last step
    is not clipped."""
    p = params_scaled
    e = x_scaled - p["mu"]
    fc_setup = objective_setup(e, False)  # same formulas, applied to the final residuals
    h = garch11_variance(p["omega"], p["alpha"], p["beta"], e, fc_setup)
    return float(p["omega"] + p["alpha"] * e[-1] ** 2 + p["beta"] * h[-1])


def garch11_loglik(mu, omega, alpha, beta, x_scaled, setup):
    e = x_scaled - mu
    h = garch11_variance(omega, alpha, beta, e, setup)
    return float(-0.5 * np.sum(np.log(2 * np.pi) + np.log(h) + e ** 2 / h)), e, h


def _feasible(omega, alpha, beta, setup) -> bool:
    lo, hi = setup["omega_bounds"]
    return lo <= omega <= hi and 0 <= alpha <= 1 and 0 <= beta <= 1 and alpha + beta <= 1


def optimality_check(params_scaled: dict, x_scaled, setup, has_mu: bool,
                     rel_steps=(1e-2, 1e-3, 1e-4), tol: float = 1e-4) -> list[str]:
    """Feasible small moves that still raise the log-likelihood by more than `tol`: each parameter
    alone, plus alpha/beta traded against each other (the only feasible direction on the
    alpha+beta=1 edge), at several step sizes. A non-empty list proves the point is not an optimum;
    an empty list is evidence, not proof."""
    p = dict(params_scaled)
    base = garch11_loglik(p["mu"], p["omega"], p["alpha"], p["beta"], x_scaled, setup)[0]
    found = []
    for r in rel_steps:
        moves = [("omega", {"omega": r * setup["v"]}), ("alpha", {"alpha": r}), ("beta", {"beta": r}),
                 ("alpha/beta trade", {"alpha": r, "beta": -r})]
        if has_mu:
            moves.append(("mu", {"mu": r * np.sqrt(setup["v"])}))
        for name, d in moves:
            for sign in (1, -1):
                q = dict(p)
                for k, s in d.items():
                    q[k] = p[k] + sign * s
                if not _feasible(q["omega"], q["alpha"], q["beta"], setup):
                    continue
                ll = garch11_loglik(q["mu"], q["omega"], q["alpha"], q["beta"], x_scaled, setup)[0]
                if ll > base + tol:
                    found.append(f"{name} step {'+' if sign > 0 else '-'}{r:g} raises loglik by {ll - base:.3g}")
        if found:
            break
    return found


# ----------------------------------------------------------------------------- engines
def _arch_start_grid(x_scaled, setup, has_mu):
    # arch's own grid for GARCH starting values (alpha x persistence), ranked by likelihood
    mu = setup["mu0"]
    target = float(np.mean((x_scaled - mu) ** 2))
    cands = []
    for a in (0.01, 0.05, 0.1, 0.2):
        for agb in (0.5, 0.7, 0.9, 0.98):
            om, b = (1 - agb) * target, agb - a
            if b < 0 or not _feasible(om, a, b, setup):
                continue
            cands.append((garch11_loglik(mu, om, a, b, x_scaled, setup)[0], (mu, om, a, b)))
    cands.sort(key=lambda c: -c[0])
    return [c[1] for c in cands]


def _fit_numpy_scaled(x_scaled, has_mu, setup, n_starts: int = 3):
    v, sd = setup["v"], np.sqrt(setup["v"])
    olo, ohi = setup["omega_bounds"]

    def to_theta(mu, om, a, b):
        return np.array(([mu / sd] if has_mu else []) + [om / v, a, b])

    def from_theta(th):
        mu = th[0] * sd if has_mu else 0.0
        return mu, th[-3] * v, th[-2], th[-1]

    def nll(th):
        mu, om, a, b = from_theta(th)
        ll = garch11_loglik(mu, om, a, b, x_scaled, setup)[0]
        return -ll / x_scaled.size if np.isfinite(ll) else 1e10

    bounds = ([(None, None)] if has_mu else []) + [(olo / v, ohi / v), (0.0, 1.0), (0.0, 1.0)]
    cons = [{"type": "ineq", "fun": lambda th: 1.0 - th[-2] - th[-1]}]
    lo_b = np.array([b[0] if b[0] is not None else -np.inf for b in bounds])
    hi_b = np.array([b[1] if b[1] is not None else np.inf for b in bounds])

    def valid(th):
        mu, om, a, b = from_theta(th)
        return np.all(np.isfinite(th)) and _feasible(om, a, b, setup)

    starts = _arch_start_grid(x_scaled, setup, has_mu)[:n_starts]
    best = None  # (theta, score, success, start_loglik); score is recomputed on the theta actually kept
    for s in starts:
        th0 = to_theta(*s)
        th, score, ok = th0, nll(th0), False
        for _ in range(3):  # restart from the result until it stops moving
            out = optimize.minimize(nll, th, method="SLSQP", bounds=bounds, constraints=cons,
                                    options={"ftol": 1e-14, "maxiter": 1000})
            cand = np.clip(out.x, lo_b, hi_b)
            if cand[-2] + cand[-1] > 1.0:  # pull a tiny joint overshoot back onto the edge
                cand[-2:] /= cand[-2] + cand[-1]
            if not valid(cand):
                break
            cand_score = nll(cand)
            if cand_score > score:  # a failed restart never overwrites a better valid point
                break
            moved = np.max(np.abs(cand - th)) > 1e-8
            th, score, ok = cand, cand_score, bool(out.success)
            if not moved:
                break
        if best is None or score < best[1]:
            best = (th, score, ok, -nll(th0) * x_scaled.size)
    if best is None or not valid(best[0]):
        raise RuntimeError("no valid GARCH(1,1) estimate found")
    start_ll = best[3]
    mu, om, a, b = from_theta(best[0])
    return {"mu": mu, "omega": om, "alpha": float(a), "beta": float(b)}, best[2], start_ll


def _fit_arch_scaled(x_scaled, mean):
    from arch import arch_model  # ImportError if missing; other errors if arch/pandas are incompatible

    res = arch_model(x_scaled, mean=mean, vol="GARCH", p=1, q=1, dist="normal", rescale=False).fit(
        disp="off", show_warning=False)
    p = res.params
    params = {"mu": float(p["mu"]) if "mu" in p else 0.0, "omega": float(p["omega"]),
              "alpha": float(p["alpha[1]"]), "beta": float(p["beta[1]"])}
    return params, int(res.convergence_flag) == 0


def arch_importable() -> bool:
    try:
        import arch  # noqa: F401  (an incompatible arch/pandas pair raises TypeError here)
    except Exception:
        return False
    return True


def fit_garch11(r, *, mean: str, scale: float, engine: str = "auto") -> dict:
    """Fit GARCH(1,1). mean and scale are required (the task decides them). Returns estimates in
    the units of r plus diagnostics; pass the result to check_garch_fit before using it."""
    has_mu = _check_contract(mean, scale)
    if engine not in ("auto", "arch", "numpy"):
        raise ValueError("engine must be 'auto', 'arch' or 'numpy'")
    x = _as_array(r) * scale
    setup = objective_setup(x, has_mu)
    used = "arch" if engine == "arch" or (engine == "auto" and arch_importable()) else "numpy"
    start_ll = None
    if used == "arch":
        ps, converged = _fit_arch_scaled(x, "Constant" if has_mu else "Zero")
    else:
        ps, converged, start_ll = _fit_numpy_scaled(x, has_mu, setup)
    ll, e, h = garch11_loglik(ps["mu"], ps["omega"], ps["alpha"], ps["beta"], x, setup)
    fc = forecast_one_step(ps, x)
    return {
        "engine": used, "mean": mean, "scale": scale,
        "mu": ps["mu"] / scale, "omega": ps["omega"] / scale ** 2, "alpha": ps["alpha"], "beta": ps["beta"],
        "sigma": np.sqrt(h) / scale, "forecast_var": float(fc) / scale ** 2,
        "loglik_scaled": ll, "converged": converged,
        "params_scaled": ps, "start_loglik_scaled": start_ll,
        "improvable": optimality_check(ps, x, setup, has_mu),
    }


# ----------------------------------------------------------------------------- checks
PERSIST_TOL = 1e-5  # SLSQP may overshoot alpha+beta <= 1 by this much (arch included)


def check_garch_fit(fit: dict, r, *, require_optimum: bool | None = None) -> dict:
    """errors: the result is unusable or not an optimum of the stated objective - fix before use.
    warnings: legitimate but worth stating in the write-up; do not 'fix' them away.
    require_optimum: whether "the likelihood can still be improved" is an error. Default: yes for the
    numpy engine; for the arch engine only a warning, because a task that says "use arch" is asking
    for arch's numbers. Pass True when the task asks for the maximum-likelihood estimate as such."""
    x = _as_array(r)
    err, warn = [], []
    vals = {k: fit.get(k) for k in ("mu", "omega", "alpha", "beta", "forecast_var")}
    if not all(v is not None and np.isfinite(v) for v in vals.values()):
        err.append(f"non-finite estimate or forecast: {vals}")
        return {"errors": err, "warnings": warn}
    a, b, om = fit["alpha"], fit["beta"], fit["omega"]
    sig = np.asarray(fit.get("sigma", []), dtype=float)
    if sig.shape != x.shape:
        err.append(f"sigma has shape {sig.shape}, expected {x.shape}")
    elif not (np.all(np.isfinite(sig)) and np.all(sig > 0)):
        err.append("sigma contains non-finite or non-positive values")
    if fit["forecast_var"] <= 0:
        err.append("forecast variance is not positive")
    if om <= 0 or a < 0 or b < 0 or a + b > 1 + PERSIST_TOL:
        err.append(f"estimates outside the parameter space (omega={om:.3g}, alpha={a:.4g}, beta={b:.4g})")
    if fit.get("improvable"):
        msg = "likelihood can still be improved: " + "; ".join(fit["improvable"])
        strict = (fit.get("engine") != "arch") if require_optimum is None else require_optimum
        (err if strict else warn).append(msg + (" (arch's own result kept, not replaced)" if not strict else ""))
    if not fit.get("converged", True):
        warn.append("optimizer did not report success (judge by the optimality check, not this flag)")
    if min(a, b) < 1e-6:
        warn.append("alpha or beta is at 0 (a legitimate boundary estimate; report it)")
    p = a + b
    if p >= 1 - 1e-9:
        warn.append(f"alpha+beta = {p:.7f}: no finite unconditional (long-run) variance exists for these "
                    "estimates; do not report omega/(1-alpha-beta) as a long-run variance")
    elif p >= 0.999:
        warn.append(f"alpha+beta = {p:.6f}: the long-run variance omega/(1-alpha-beta) exists but is very "
                    f"sensitive to parameter error (1/(1-alpha-beta) = {1 / (1 - p):.3g})")
    else:
        ratio = om / (1 - p) / x.var()
        if not 0.2 < ratio < 5:
            warn.append(f"long-run variance is {ratio:.3g} x the sample variance; check units")
    return {"errors": err, "warnings": warn}


def rolling_garch11_forecasts(r, window: int, *, mean: str, scale: float, engine: str = "auto",
                              require_optimum: bool | None = None) -> dict:
    """One-step-ahead variance forecast for t = window..n-1, each fitted on r[t-window:t] only
    (strictly past data). Every window goes through check_garch_fit: an error stops with the window
    position; warnings are returned as (t, message) pairs so they reach the write-up."""
    x = _as_array(r)
    out = np.full(x.size, np.nan)
    warnings_ = []
    for t in range(window, x.size):
        w = x[t - window:t]
        f = fit_garch11(w, mean=mean, scale=scale, engine=engine)
        rep = check_garch_fit(f, w, require_optimum=require_optimum)
        if rep["errors"]:
            raise RuntimeError(f"window ending before t={t}: {rep['errors']}")
        warnings_ += [(t, m) for m in rep["warnings"]]
        out[t] = f["forecast_var"]
    return {"forecast_var": out, "warnings": warnings_}


# ----------------------------------------------------------------------------- self-test
def _simulate(n, omega, alpha, beta, mu=0.0, seed=0):
    rng = np.random.default_rng(seed)
    r = np.empty(n)
    h = omega / (1 - alpha - beta)
    for t in range(n):
        e = np.sqrt(h) * rng.standard_normal()
        r[t] = mu + e
        h = omega + alpha * e ** 2 + beta * h
    return r


def _datasets():
    rng = np.random.default_rng(1)
    jump = rng.normal(0.003, 0.01, 100)
    jump[:10] += 0.04
    return {
        "long_3000": _simulate(3000, 2e-6, 0.08, 0.90, seed=0),
        "short_jump_100": jump,  # the case that exposed the old Constant-mean bug
        "near_unit_1500": _simulate(1500, 1e-7, 0.05, 0.945, seed=3),
        "drift_1000": _simulate(1000, 5e-6, 0.10, 0.85, mu=8e-4, seed=4),
    }



# v20110: record calls for the graph router (see _trace.py); behaviour is unchanged.
try:
    from qfref._trace import traced as _traced
except ImportError:  # run as a plain script
    _traced = None
if _traced is not None:
    fit_garch11 = _traced(fit_garch11)
    rolling_garch11_forecasts = _traced(rolling_garch11_forecasts)
    check_garch_fit = _traced(check_garch_fit, check=True)

if __name__ == "__main__":
    has_arch = arch_importable()
    data = _datasets()
    print(f"arch importable: {has_arch}")

    # 1. objective identity: our log-likelihood and variance path = arch.fix() for the same parameters
    if has_arch:
        from arch import arch_model
        worst = 0.0
        for name, r in data.items():
            for mean in ("Zero", "Constant"):
                for scale in (1.0, 100.0):
                    x = r * scale
                    setup = objective_setup(x, mean == "Constant")
                    v = setup["v"]
                    for (a, b) in ((0.05, 0.9), (0.2, 0.5), (0.01, 0.98), (0.0, 0.0)):
                        mu = x.mean() * 0.5
                        om = v * (1 - a - b) if a + b < 1 else v * 0.01
                        params = ([mu] if mean == "Constant" else []) + [om, a, b]
                        fx = arch_model(x, mean=mean, vol="GARCH", p=1, q=1, rescale=False).fix(params)
                        ll, e, h = garch11_loglik(mu if mean == "Constant" else 0.0, om, a, b, x, setup)
                        d_ll = abs(ll - fx.loglikelihood) / max(1, abs(ll))
                        d_h = np.max(np.abs(np.sqrt(h) / np.asarray(fx.conditional_volatility) - 1))
                        ps = {"mu": mu if mean == "Constant" else 0.0, "omega": om, "alpha": a, "beta": b}
                        fa = float(fx.forecast(horizon=1, reindex=False).variance.values[-1, 0])
                        d_f = abs(forecast_one_step(ps, x) / fa - 1)
                        worst = max(worst, d_ll, d_h, d_f)
        # short Constant sample: the case where forecast re-initialisation matters
        xs = np.random.default_rng(3).normal(0, .01, 30) * 100
        fs = fit_garch11(xs / 100, mean="Constant", scale=100, engine="numpy")
        pp = fs["params_scaled"]
        fa = arch_model(xs, mean="Constant", vol="GARCH", p=1, q=1, rescale=False).fix(
            [pp["mu"], pp["omega"], pp["alpha"], pp["beta"]]).forecast(horizon=1, reindex=False)
        d_short = abs(fs["forecast_var"] * 1e4 / float(fa.variance.values[-1, 0]) - 1)
        worst = max(worst, d_short)
        assert worst < 1e-9, f"objective or forecast differs from arch.fix(): {worst:.2e}"
        print(f"[1] loglik, variance path and one-step forecast = arch.fix() on 4 datasets x 2 means x 2 scales "
              f"x 4 parameter sets + a 30-point Constant sample (max rel diff {worst:.1e})")

    # 2. numpy engine: reliable on every case, invariant to scale; 3. classify differences from arch
    print("[2-3] dataset          mean      scale | numpy alpha  beta     loglik       start->end    "
          "| arch alpha  beta     loglik      | verdict")
    for name, r in data.items():
        for mean in ("Zero", "Constant"):
            np_fits = {}
            for scale in (1.0, 100.0):
                f = fit_garch11(r, mean=mean, scale=scale, engine="numpy")
                rep = check_garch_fit(f, r)
                assert not rep["errors"], (name, mean, scale, rep)
                assert f["loglik_scaled"] >= f["start_loglik_scaled"] - 1e-9
                np_fits[scale] = f
                line = (f"      {name:16s} {mean:9s} {scale:5g} | {f['alpha']:.5f} {f['beta']:.5f} "
                        f"{f['loglik_scaled']:12.4f} {f['loglik_scaled'] - f['start_loglik_scaled']:+10.3f} ")
                verdict = "-"
                if has_arch:
                    g = fit_garch11(r, mean=mean, scale=scale, engine="arch")
                    d = f["loglik_scaled"] - g["loglik_scaled"]
                    assert d > -1e-3, f"numpy fit worse than arch on {name}/{mean}/{scale}: {d}"
                    if abs(d) <= 1e-3 and abs(f["alpha"] - g["alpha"]) < 2e-3 and abs(f["beta"] - g["beta"]) < 2e-3:
                        verdict = "same optimum"
                    elif g["improvable"]:
                        verdict = f"arch stopped early (+{d:.4f} available; check flags it)"
                        assert any("improved" in w for w in check_garch_fit(g, r)["warnings"])
                    elif abs(d) <= 1e-3:
                        verdict = "flat likelihood: different parameters, same loglik"
                    else:
                        verdict = f"arch at a worse local optimum (+{d:.4f})"
                    line += f"| {g['alpha']:.5f} {g['beta']:.5f} {g['loglik_scaled']:12.4f} | {verdict}"
                print(line)
            a1, a100 = np_fits[1.0], np_fits[100.0]
            assert abs(a1["alpha"] - a100["alpha"]) < 1e-3 and abs(a1["beta"] - a100["beta"]) < 1e-3, \
                f"numpy engine not scale-invariant on {name}/{mean}"
            assert abs(a1["forecast_var"] / a100["forecast_var"] - 1) < 1e-2

    # 4. the checker catches unusable or stalled results
    r = data["long_3000"]
    good = fit_garch11(r, mean="Zero", scale=100, engine="numpy")
    assert check_garch_fit(dict(good, forecast_var=-1.0), r)["errors"]
    assert check_garch_fit(dict(good, sigma=np.full(r.size, np.nan)), r)["errors"]
    assert check_garch_fit(dict(good, alpha=0.6, beta=0.6), r)["errors"]
    x = r * 100
    setup = objective_setup(x, False)
    stalled = {"mu": 0.0, "omega": setup["v"] * 0.02, "alpha": 0.03, "beta": 0.95}
    assert optimality_check(stalled, x, setup, False), "a starting point was accepted as an optimum"
    # a point on the alpha+beta=1 edge where only a joint alpha/beta move improves (found in review)
    setup1 = objective_setup(r, False)
    edge = {"mu": 0.0, "omega": 2.6823282025649387e-08, "alpha": 0.01, "beta": 0.99}
    assert any("trade" in m for m in optimality_check(edge, r, setup1, False)), "edge counterexample missed"
    # long-run variance messages
    w_edge = check_garch_fit(dict(good, alpha=0.1, beta=0.9), r)["warnings"]
    assert any("no finite unconditional" in m for m in w_edge)
    w_near = check_garch_fit(dict(good, alpha=0.1, beta=0.8995), r)["warnings"]
    assert any("very sensitive" in m for m in w_near)
    assert not check_garch_fit(dict(good, alpha=0.1, beta=0.9000007), r)["errors"]  # optimizer tolerance
    assert check_garch_fit(dict(good, alpha=0.1, beta=0.9001), r)["errors"]
    try:
        fit_garch11(np.zeros((30, 2)) + 0.01, mean="Zero", scale=100)
        raise SystemExit("2-D input was accepted")
    except ValueError:
        pass
    try:
        fit_garch11(r, mean="Zero")  # type: ignore[call-arg]
        raise SystemExit("scale was not required")
    except TypeError:
        pass
    print("[4] checker flags negative forecast, NaN sigma, infeasible params, a stalled start, the alpha/beta edge "
          "counterexample; long-run messages split; 2-D input and missing scale rejected")

    # 5. rolling forecasts honour scale and use strictly past data
    fc1 = rolling_garch11_forecasts(r[:330], window=300, mean="Zero", scale=1, engine="numpy")["forecast_var"]
    fc100 = rolling_garch11_forecasts(r[:330], window=300, mean="Zero", scale=100, engine="numpy")["forecast_var"]
    assert np.isnan(fc1[:300]).all() and np.isfinite(fc1[300:]).all()
    assert np.max(np.abs(fc1[300:] / fc100[300:] - 1)) < 1e-2
    msg = "[5] rolling forecasts: scale passed through, scale=1 and scale=100 agree"
    if has_arch:  # arch stopping early inside a window must reach the caller (found in review)
        ro = rolling_garch11_forecasts(data["near_unit_1500"][:301], window=300, mean="Constant", scale=1, engine="arch")
        assert any("improved" in m for _, m in ro["warnings"]), ro["warnings"]
        msg += "; per-window warnings reach the caller"
    print(msg)
    print("garch11 self-test passed")

# GARCH fitting: numerical scale, optimizer termination and reported units

The task description inside <task_instructions> takes priority over this card: where it gives a different formula, input, setting or convention, follow the task description.

Use this implementation note with the conditional-volatility formulas. Preserve the specified return series, mean model, initialization, likelihood sample and parameter domain. Numerical scaling is optional only when the specification permits it; a native-unit fit requirement takes precedence.

**Runnable implementation, use it first:** `from qfref.garch11 import fit_garch11, check_garch_fit, rolling_garch11_forecasts`.
- `fit = fit_garch11(r, mean="Zero", scale=100)`: `r` is one 1-D series of returns in the task's units. `mean` (`"Zero"` or `"Constant"`) and `scale` (100 = fit percent returns, 1 = fit native returns) are required: take them from the task; when the task leaves the units open, use 100. It uses `arch` when `import arch` works and otherwise a scipy fit of the same likelihood (arch's backcast start, bounds and one-step forecast), so the two agree.
- Results come back in the units of `r`: `fit["omega"]`, `fit["alpha"]`, `fit["beta"]`, `fit["mu"]`, `fit["sigma"]` (conditional volatility path, one value per return), `fit["forecast_var"]` (next-day variance), `fit["engine"]`. Standardized residuals: `(r - fit["mu"]) / fit["sigma"]`.
- `report = check_garch_fit(fit, r)`: fix every item in `report["errors"]` before using the estimates (for example a fit that stopped at its starting values); state `report["warnings"]` in your notes.
- Rolling refits on strictly past windows: `rolling_garch11_forecasts(r, window, mean=..., scale=...)` returns `{"forecast_var": array, "warnings": [...]}`; position `t` holds the forecast for day `t` from `r[t-window:t]`.
Write the likelihood yourself only if the task prescribes a different model, start or optimizer; the sections below describe what the module does.

## Recipe first (arch, daily returns)

Set `MEAN` to the mean model the task states (`"Zero"` or `"Constant"`). Do not silence warnings before the fit.

**A. The task leaves the estimation units open:** fit percent returns and convert back.

1. Fit `arch.arch_model(100 * r, vol="GARCH", mean=..., rescale=False).fit(disp="off")`; the default is GARCH(1,1).
2. Convert to decimal daily units: divide $\omega$ by $100^2$; $\alpha$ and $\beta$ are unchanged; divide the one-step variance forecast (`forecast(horizon=1, reindex=False).variance`, last row) by $100^2$ and the conditional volatility path by 100.
3. Apply the requested annualization only after returning to decimal daily units.

**B. The task fixes native units:** keep $r$ as given. First fit with `arch` and `rescale=False`. If arch is not usable, or it stops at its starting values, maximize the same likelihood yourself by the procedure in the GARCH(1,1) fit-algorithm entry ("maximum likelihood without `arch`"), with scale $c = 1$: arch's backcast start, the variance recursion and Gaussian likelihood, parameters optimized as $\omega / v$ so their scale is never a problem. Do not substitute a different variance start (such as $h_1$ = sample variance) unless the task states it: a different start gives different estimates.

After either: check that no small feasible move of the parameters raises the log-likelihood (each parameter alone, and alpha traded against beta when alpha + beta is at 1), that `omega / (1 - alpha - beta)` is near the sample variance in the same units, and that persistence is below one. If alpha + beta is at 1, there is no finite long-run variance: report that rather than a number. For many rolling-window refits, start each window from the previous window's estimate.

## Inputs and units

Before fitting, verify finite observations, date alignment, sample length and nonzero variation. Do not confuse raw portfolio returns, excess returns and model innovations. If a zero conditional mean is specified, fitting a constant mean is a different model.

When allowed, fitting small decimal returns on a percent scale can improve numerical conditioning. For a positive scale $c$ and $y_t=cr_t$, use the same transformed initialization:

$$
\mu_y=c\mu_r,\qquad \omega_y=c^2\omega_r,\qquad
h_{y,t}=c^2h_{r,t},\qquad \sigma_{y,t}=c\sigma_{r,t}.
$$

The dimensionless coefficients $\alpha,\beta$ stay unchanged. A percent-return fit has $c=100$; convert the intercept and variances back by $100^2$, and means/standard deviations by $100$. Report the factor actually applied, not a factor inferred from a parameter's size. Scaling data changes neither the return definition nor its observation clock.

For the same $n$ Gaussian likelihood observations, the reported log likelihood obeys:

$$
\ell_r=\ell_y+n\ln c.
$$

This comparison requires the same mean specification, transformed variance seed, innovation distribution, sample and likelihood normalization. Numerical optimizers need not return exactly equivalent parameter estimates after a scale change.

## Python arch scaling choices

In `arch_model`, `rescale=None` warns about poor scale without applying a change; `rescale=True` permits automatic power-of-ten scaling and the fitted result exposes `scale`; `rescale=False` disables that automatic adjustment/check. If scaling manually, track that factor and any automatic factor so conversion is applied once. Prefer one explicit scaling mechanism. An output-unit conversion does not retroactively change the units used for estimation.

## Fitting daily returns with arch

Daily decimal returns (of order 0.01) are badly scaled for arch's optimizer: it warns with a DataScaleWarning and can stop at or near its starting values (for example alpha 0.01, beta 0.97 exactly). Where the task leaves the estimation units open, one remedy is to fit on percentage returns, `arch_model(100 * r, ..., rescale=False)`, then convert back to the data's units before reporting or using the results: omega and every variance divided by $100^2$, volatilities divided by 100; alpha and beta are unit-free. Where the task fixes the units (for example native returns, no rescaling), keep them: pass `rescale=False`, try several feasible starting vectors through `fit(starting_values=...)`, tighten the optimizer tolerance if needed, and keep the start whose fit has the highest log-likelihood in those native units. A higher likelihood shows that an earlier fit was worse; it does not prove a global maximum. Estimates equal to round starting values are a lead to compare against other starts, not proof by themselves that the fit failed. In native daily units arch's optimizer can stay at every starting vector it is given, because omega is many orders of magnitude smaller than alpha and beta. Then reparameterize instead of rescaling the data: keep the returns in native units and maximize the same Gaussian GARCH log-likelihood $-\tfrac12\sum_t(\ln 2\pi h_t+r_t^2/h_t)$ over rescaled parameters ($\omega$ divided by the mean squared residual), as in the fit-algorithm entry's "maximum likelihood without `arch`" topic. Initialize the recursion as the task states; if it states nothing, use arch's backcast, because a different start moves the estimates. Report $\omega$ in native units and confirm the log-likelihood is at least that of the arch result. Check that the reported omega/(1 - alpha - beta) equals the reported long-run variance in the same units.

## Diagnose an apparent fit

Do not silence warnings before a fit: arch's DataScaleWarning and convergence warnings are the first sign of a poorly scaled or failed optimization. A result object does not establish convergence. Inspect `convergence_flag`, `optimization_result`, finite objective value, admissible parameters and positive filtered variances. Compare the returned objective with its value at the actual starting vector. Repeated estimates at a library's starting grid, zero iterations or an almost unchanged vector are leads to inspect the stopping condition and scaling, not proof that the estimate is wrong. Initial grids are version-dependent; inspect the installed implementation instead of treating a remembered grid as a model identity.

When permitted, compare alternative feasible starts or scaled fits in common likelihood units. Do not select an infeasible point because its reported objective looks better, clip a result without refitting, substitute unconditional variance for a requested forecast, or change the prescribed estimator silently. A convergence flag alone does not prove a global optimum.

After fitting, keep filtered variance, the next-observation forecast and long-run variance separate. Their definitions and multi-step recursion are in the conditional-volatility entry. Validate all output units together, especially the intercept and long-run variance after a percent-scale fit.

## Sources

[arch model settings](https://arch.readthedocs.io/en/stable/univariate/introduction.html) and [result API](https://arch.readthedocs.io/en/stable/univariate/generated/arch.univariate.base.ARCHModelResult.html), scaling and optimizer diagnostics. The dimensional and likelihood identities follow directly by substituting $y=cr$ in the Gaussian conditional density. This is numerical implementation guidance, not a new volatility estimator.

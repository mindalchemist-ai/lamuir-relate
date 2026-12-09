# Fitting a GARCH(1,1) with `arch`: units, convergence and conversion back

The task description inside <task_instructions> takes priority over this card: where it gives a different formula, input or convention, follow the task description.

**Runnable implementation, use it first:** `from qfref.garch11 import fit_garch11, check_garch_fit, rolling_garch11_forecasts`.
- `fit = fit_garch11(r, mean="Zero", scale=100)`: `r` is one 1-D series of returns in the task's units. `mean` (`"Zero"` or `"Constant"`) and `scale` (100 = fit percent returns, 1 = fit native returns) are required: take them from the task; when the task leaves the units open, use 100. It uses `arch` when `import arch` works and otherwise a scipy fit of the same likelihood (arch's backcast start, bounds and one-step forecast), so the two agree.
- Results come back in the units of `r`: `fit["omega"]`, `fit["alpha"]`, `fit["beta"]`, `fit["mu"]`, `fit["sigma"]` (conditional volatility path, one value per return), `fit["forecast_var"]` (next-day variance), `fit["engine"]`. Standardized residuals: `(r - fit["mu"]) / fit["sigma"]`.
- `report = check_garch_fit(fit, r)`: fix every item in `report["errors"]` before using the estimates (for example a fit that stopped at its starting values); state `report["warnings"]` in your notes.
- Rolling refits on strictly past windows: `rolling_garch11_forecasts(r, window, mean=..., scale=...)` returns `{"forecast_var": array, "warnings": [...]}`; position `t` holds the forecast for day `t` from `r[t-window:t]`.
Write the likelihood yourself only if the task prescribes a different model, start or optimizer; the sections below describe what the module does.

## Algorithm

Inputs: daily decimal returns $r$; the mean model and distribution the task names (zero or constant mean; normal or Student t).

1. Units: if the task explicitly says to fit raw (unscaled) returns, fit $r$ (case 2); otherwise fit $100 r$ (case 1). Small decimal returns are not a reason for case 2: a fit on raw decimal returns often stops at its starting values.
2. Fit a GARCH(1,1) with `arch.arch_model(x, vol="GARCH", p=1, o=0, q=1, mean=..., dist=..., rescale=False)` and `.fit(disp="off")`.
3. Compare the fitted volatility parameters with the model's starting values (`res.model.volatility.starting_values` on the residuals); if they are equal, the optimizer did not move. If the task leaves the units open, refit with case 1. If the task fixes native units, keep them: do not switch to percent returns; maximize the same likelihood with the rescaled parameters of the Topic below and report that fit, noting that arch stopped at its starting values.
4. In case 1 convert back: divide $\omega$ and every variance by $100^2$, every volatility and the mean by 100; $\alpha$ and $\beta$ are unchanged.
5. Print $\omega$, $\alpha$, $\beta$, $\alpha + \beta$ and the mean conditional volatility in decimal units.

## Checks

1. $\alpha + \beta < 1$, and neither parameter equals its starting value.
2. In decimal units, $\omega$ is far below $10^{-3}$ and the daily conditional volatility is far below $0.1$.
3. Annualizing a daily volatility multiplies by $\sqrt{B}$ once; a quantity already in one-day units is not divided by $\sqrt{B}$ again.

## Topic: GARCH(1,1) by maximum likelihood without `arch`, reproducing its estimates

**Purpose:** Fit a GARCH(1,1) with `scipy.optimize.minimize` so that the parameters and conditional volatilities match what `arch.arch_model(...).fit()` would give.

**When to use:** The environment has no usable `arch` package (an import fails for any reason, or the environment note says it is not installed) and the task asks for a GARCH(1,1) fit, conditional volatilities or GARCH-filtered quantities; or the task fixes native units and `arch` stops at its starting values (Algorithm step 3). Otherwise, when `arch` is usable, use it.

**Constraints:**
- Data scale as the task states: percent returns ($c = 100$) when the task asks for them or leaves the units open; native returns ($c = 1$) when the task fixes native units. Never rescale data the task says not to rescale; for conditioning, rescale the parameters instead (step 3). Mean model as the task names it (zero mean: residuals are the scaled returns; constant mean: subtract the constant, estimated jointly).
- Variance recursion $h_t = \omega + \alpha \varepsilon_{t-1}^2 + \beta h_{t-1}$, started with the `arch` backcast for the unobserved lag: with $\tau = \min(75, T)$ and weights $w_i = 0.94^i / \sum_{j<\tau} 0.94^j$, $\mathrm{backcast} = \sum_{i=0}^{\tau-1} w_i \varepsilon_i^2$, and $h_1 = \omega + (\alpha + \beta)\,\mathrm{backcast}$. Compute the backcast once, from the starting residuals (the scaled returns minus their sample mean for a constant mean), and keep it fixed during the optimization, as `arch` does. A start at the sample variance or at $\varepsilon_1^2$ gives different estimates; use one only if the task states it.
- Normal log-likelihood $-\frac{1}{2}\sum_t \left(\ln 2\pi + \ln h_t + \varepsilon_t^2 / h_t\right)$, maximized subject to $\omega > 0$, $\alpha \ge 0$, $\beta \ge 0$, $\alpha + \beta < 1$.

**How to implement:**
1. Check the inputs and print them: the return series, its unit, the mean model, and the sample the task names for the fit.
2. Build the scaled residuals and the backcast of the Constraints. Let $v$ be the mean squared starting residual.
3. Minimize the negative log-likelihood with `scipy.optimize.minimize(method="SLSQP")` over $(\omega / v, \alpha, \beta)$ (and $\mu / \sqrt{v}$ for a constant mean), so every parameter is of order one whatever the data scale: bounds $\omega / v \in [10^{-8}, 10]$, $\alpha, \beta \in [0, 1]$, the inequality $1 - \alpha - \beta \ge 0$, and several starting points (for example $\alpha \in \{0.05, 0.1\}$, $\beta \in \{0.8, 0.9\}$, $\omega = v(1 - \alpha - \beta)$); keep the lowest objective.
4. Convert back with the scale $c$ actually used: $\omega$ and variances divided by $c^2$, volatilities and the mean by $c$; standardized residuals $\varepsilon_t / \sqrt{h_t}$ are unit-free.
5. One-step-ahead variance, when the task needs the next day's volatility: $h_{T+1} = \omega + \alpha \varepsilon_T^2 + \beta h_T$.

**Limitations and cautions:** Fitting decimal returns directly is badly scaled and stops near the starting values; a different variance start or mean model shifts every estimate, and with it every GARCH-filtered quantile.

**Double check:** The optimizer reports success, and no small feasible move raises the log-likelihood: try each parameter alone and, when $\alpha + \beta$ is at 1, $\alpha$ up with $\beta$ down by the same amount and the reverse. The mean of $\varepsilon_t^2 / h_t$ is close to 1. If a move improves the fit, add starting points and refit (rescaling the parameters, not data the task fixes). When $\alpha + \beta$ is at 1 there is no finite long-run variance; do not report $\omega / (1 - \alpha - \beta)$ as one.

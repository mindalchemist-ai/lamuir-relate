# Monte Carlo sensitivities by bump-and-revalue, and AR(1)/OU fits from dated observations

The task description inside <task_instructions> takes priority over this card: where it gives a different formula, a bump or a convention, follow the task description.

## Algorithm 1: bump-and-revalue with common random numbers

Inputs: a pricing model with parameters $\theta$, bump sizes, a seed, and the numbers of paths and steps.

1. Create the generator from the seed and draw the standard normals $Z$ once, in the shape the base price uses.
2. Write the pricer as a function of $(\theta, Z)$ that simulates every path from $Z$ only, with no call to the generator inside.
3. Base price: $V_0 = \mathrm{PRICE}(\theta, Z)$.
4. For each sensitivity, take the absolute bump $h$ (for a relative bump of $p$ percent, $h = \theta_i p/100$), price $V_{\pm} = \mathrm{PRICE}(\theta_i \pm h, Z)$, and set the sensitivity to $(V_{+} - V_{-})/(2h)$, with the bump and denominator exactly as the task states them.
5. Recompute every quantity that depends on the bumped parameter inside the revaluation (simulated paths, drift or mean-reversion terms, seasonal levels, discounting); keep everything else, including the random draws, identical.
6. Standard error: compute the quotient path by path from the paired payoffs, $d_i = (\text{payoff}_i(\theta_i + h) - \text{payoff}_i(\theta_i - h))/(2h)$; the sensitivity is the mean of $d_i$ and its standard error is `np.std(d, ddof=1) / np.sqrt(N)`.
7. Report the base price and every sensitivity.

The base price must equal PRICE(theta, Z) with the same Z, so that the base and the bumped prices share every random draw. A pricing function that keeps drawing from a shared generator (calling a generator inside the function, or advancing one global generator) gives every call different numbers; the difference quotient then carries noise of order $\sqrt{2}\,\mathrm{SE}_{\mathrm{price}}/h$, which for a small bump is far larger than the sensitivity itself and can have the wrong sign.

Two layouts of the random numbers (array shape, draw order, one scalar draw per step versus one array) give different paths, so prices from two layouts agree only within sampling error, never digit for digit. Do not assert that a revalued base price equals an earlier figure exactly: price the base, up and down with one function and one array, and let that base replace the earlier figure.

When an output field records a bump size, write it in the unit its definition or the stated input gives: a relative change as a fraction (0.01 for one percent) where the input is a fraction, percentage points where the field is defined in percent, an absolute parameter increment where the bump is absolute. Check that the written value, applied through the stated formula, reproduces the parameter change used in the calculation.

## Checks

1. Repeating PRICE(theta, Z) returns the identical number.
2. The sign of each sensitivity matches the payoff: for example a call on heating degree days, $\max(T_{\mathrm{base}} - T, 0)$ summed, loses value when temperatures rise, so its temperature delta is negative.
3. With a second seed (same number of paths) each sensitivity stays within a few standard errors; with independent draws the two values can differ in sign.
4. Halving $h$ changes a smooth sensitivity only slightly.
5. A recorded bump size reproduces the parameter change used (see the bump-unit rule above).

## Algorithm 2: AR(1) / discretized OU fit on dated observations

Inputs: dated values $x(\text{date})$, an optional group (for example the year), and the step $\Delta t$.

1. Sort by group, then by date.
2. Form pairs $(x_t, x_{\mathrm{next}})$ only where the next date is exactly one step later and both rows are in the same group.
3. Regress $\Delta x = x_{\mathrm{next}} - x_t$ on $x_t$ with an intercept: $\Delta x = \alpha + \beta x_t + \varepsilon$.
4. Map to the continuous model: $\kappa = -\beta/\Delta t$ and $\sigma = \mathrm{sd}(\varepsilon)/\sqrt{\Delta t}$ with divisor $n-1$, or the mapping the task states.
5. Print the number of pairs and compare it with the count the calendar implies.

Merging or grouping can reorder rows; sort again before forming pairs. A shift by one row is a one-step lag only after sorting and only where no date is missing.

Algorithm 1 merged in v20111 with the former `bump_and_revalue` entry, which is no longer attached separately.

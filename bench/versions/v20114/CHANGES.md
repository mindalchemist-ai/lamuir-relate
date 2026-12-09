# v20114

Base: v20113 (frozen, tree hash a9c4b03ef73b3d84). Three changes, all general; none names a task, file or value.

1. **Removed the 3-line levels/changes note from the solver prompt.**
   - The note ("A one-step change ... has one value fewer than its levels ...") was the only prompt difference between v20111 and v20113 for tasks with no hint or card change.
   - In the v20113 full run (54/86), none of the 11 lost trajectories used it; it appears only in the prompt.
   - Its target, crypto-funding, still failed upstream, in cleaning (2188 vs 2190 levels).
   - It re-rolled every task's trajectory without a measured gain, so it is out. For tasks with no other change, the prompt is again exactly v20111's.
2. **`forward_start.md`: payment arrangement (revised after Codex review, 2026-12-08).**
   - New rule, narrow: when the task asks to value the periods as separate forward-start options and add them, and describes no delayed or accumulated payment, each option can be read as paid at its own fixing (p = e).
   - The assumption is stated where the output format has room for notes; otherwise in the final message, without adding fields to a fixed schema.
   - For any other cliquet, the payment arrangement must first be settled from the contract. The card says no payment date is a correct default in general.
   - Coupon check: with equal periods, the same terms, constant parameters and p = e, the value of period i is proportional to exp(−q·s_i). It declines for q > 0, stays flat for q = 0 and rises for q < 0. (The first draft wrongly said "nonzero q".)
   - Reason: cliquet-ratchet-pricing, whose statement asks to sum the forward-start options, discounted every coupon to maturity in the v20113 run.
3. **`portfolio_attribution.md`: rebalance double check.**
   - Print the beginning weights of the first period after each rebalance date the task lists. They must equal the target weights.
   - Reason: in the v20113 run, brinson-sector-attribution rebalanced only in January and then let weights drift all year, despite an explicit quarterly schedule. The months from April on failed.

4. **Solver output check `nested_key_problems` (rule K, tier doubt, guarded on its own like `grid_problems`).**
   - The existing key check looks for a key anywhere in the file. This check takes the JSON template the statement gives for this output file (`"weight_snapshot_march": {"XLK": float, ..., "CASH": float}`) and checks those keys inside the output object of that name.
   - Scope (revised after Codex review): only templates in the part of the statement that names this output file count. A file named under /data/ or /input/ is an input and does not count.
   - It abstains when that part speaks of examples, placeholders or data-dependent keys, and when it gives two different key lists for one object.
   - It reports only when the object shares a key with the template, or when the missing keys occur elsewhere in the same file.
   - Reason: in tgt-v20114-a, brinson's values were all right, but `weight_snapshot_march` was keyed by the held ETFs (VGT, IYF) instead of the sector keys.
   - Replay over all 795 stored JSON outputs: one hit, exactly that failing output; zero on passing outputs.
   - Tests: tests/test_nested_keys.py, 11 cases, including the two false-positive cases Codex reproduced (keys stated to be examples; template belonging to an input file). 48 tests in all pass.

Targeted runs of the first three changes (tgt-v20114-a/b-20261208, 6 tasks × 2):
- barrier-garch-var, bl-regime-hmm, cliquet-ratchet-pricing and kelly-var-sizing: 2/2 each.
- brinson-sector-attribution: 1/2 (the key failure above).
- etf-overlap-redemption-pressure: 0/2, on fields whose formula or type the statement does not give (share_turnover, premium_discount_transfer_bps, top30_counts). Left alone: also failed in v20111, history 4/19.

Router graph: `store/router-v20114.db`, rebuilt after the card revision on 2026-12-08, with
`LAMUIR_QFREF=bench/versions/v20114/qfref LAMUIR_STORE=store/router-v20114.db python3 -m lamuir_router.build`.
- Checked: routing barrier-garch-var returns the GARCH package, and all 280 manifest hashes match v20114's qfref.
- Runs of v20114 must set `LAMUIR_STORE` to this file and pass `--version v20114`.

Tests: `cd tests && LAMUIR_COLCHECK_VERSION=v20114 python3 -m unittest test_listed_columns test_grid_check`: OK.

Not changed on purpose:
- **barrier-garch-var:** the statement allows both independent and covariance variance shares, and the run took the covariance reading. Picking one would encode the grader's convention.
- **kelly-var-sizing:** the existing card already says pooled and pathwise Sharpe differ, and that a scaled scheme keeps its Sharpe; the run ignored both.
- **bl-regime-hmm:** an EM implementation difference (11 vs 25 iterations) whose exact cause was not pinned.
- **etf-overlap:** also failed in v20111.

Not added (Codex review, 2026-12-08):
- **Brinson identity check.** The statement defines the annual effects as arithmetic sums of monthly effects, and active_return as a difference of compound returns, so the two do not match in general. The passing run b has effects summing to 0.01024 and active 0.01279.
- **Sharpe-consistency check.** It depends on the scaling, cash and return conventions, which the output does not show.
- **EM static code check.** Aliases and wrappers make text matching unreliable.

These checks are not added because they cannot diagnose the errors reliably. That does not mean the errors cannot be fixed.

Status: not frozen. The final code (card revision plus scoped check) has not been run; only offline tests and replay.

---

# v20113

**Base.** A copy of `versions/v20112` (column-list check and missing-column hint) taken on 2026-12-07. v20112 stays
frozen. Two general mechanisms, each aimed at a root cause found in a raw trajectory of the full v20111 run. Neither
names a task, a file or a value.

## 1. Solver: the row grid a statement declares (`grid_problems`)

**Root cause (event-study-earnings, v20111).** `abnormal_returns.csv` had 80 x 11 rows and `relative_day` ran from -5
to +5, but the `event_date` column held each row's own trading date. Grouped by (ticker, event_date), every event had
one row, so the grader's "11 AR rows per event" test and the CAR-from-AR test failed. The statement says "One row per
(ticker, event_date, relative_day)" and "`relative_day`: integer from -5 to +5", and no check read that.

**Check.** In the output file's section (same scoping as the column-list parser), read "One row per (k1, ..., kn)" and
an integer range declared for exactly one key column ("`k`: integer from A to B", "`k` in [A, B]"). Then, definite:
- a key value outside the range is reported;
- each combination of the other key columns must have every value of the range; if not, the hint says how many
  groups are short and that the group columns probably hold a per-row value instead of the group's key.
The completeness test is skipped when the section allows partial groups ("partial", "fewer", "where available", ...).
Key uniqueness alone is not checked: "one row per (K, T)" is used loosely (a passed dupire output writes calls and puts
on separate rows).

**Offline.** `tests/test_grid_check.py`: 8 tests, all pass. Replay over 578 output CSVs of eight runs: one flag, the
failed event-study output above; no flag on any passed output. Statements the check can read: 4 key declarations, one
with a range (event-study); it is general but currently touches one task.

**Guard (pre-freeze review).** `output_findings` drops every finding when any one check raises, so `grid_problems`
catches its own exceptions and returns nothing (logged as "grid check skipped"). No past run logged an
`output_findings error`.

## 2. Card: portfolio sorts (`qfref/entries/portfolio_sorts.md`)

**Root cause (double-sort, v20111 and v20102).** The statement asks for a dependent double sort ("beta first"). The
model used quintiles on both signals but bucketed momentum on the whole eligible cross-section (an independent sort),
so the bottom-beta x top-momentum cell was often empty: 609 emitted months instead of 695, and every value test failed.
(The earlier failure analysis said "10 x 10"; the trajectory shows 5 x 5 with the wrong conditioning.) No card covered
sorts: the task got backtest, unit, performance and window cards only. This is missing knowledge, so a card.

**Card.** Topic 1: bucket labels from ranks (stable sort, tie-break, `min(k, floor(k r / n) + 1)`; why `pd.qcut` differs).
Topic 2: independent versus dependent double sorts, the wording that means dependent, and a double check (a dependent
sort's cell holds about first-bucket-size / k names and is rarely empty; many empty cells mean an independent sort).
Index match phrases: "double sort", "dependent sort", "conditional sort", ... Of the 86 statements it attaches to
double-sort only.

**Router graph.** Adding a card changes `index.json`, which is in every route's manifest, so v20111's router graph
would make the solver reject every package. v20113 has its own graph: `store/router-v20113.db`, built with
`LAMUIR_QFREF=bench/versions/v20113/qfref LAMUIR_STORE=store/router-v20113.db python3 -m lamuir_router.build`
(`LAMUIR_STORE` is a new override in `lamuir_router/__init__.py`; the default `store/router.db` is unchanged).
Checked: routing structured-note-risk with it gives the GARCH package and all 280 manifest hashes match v20113's qfref.
Runs of v20113 must set `LAMUIR_STORE` to this file.

## 3. Solver prompt: levels and their one-step changes (added after the targeted run)

**Root cause (geometric-mean-reverting-jd, v20102 and v20111, same error both times).** The model put the log level and
its next-day change in one table and dropped the row whose change is NaN, which also removed a level: `n_obs` came out
one short and `n_changes == n_obs` (the grader requires `n_changes == n_obs - 1`). The statement is clear; the model
did not follow it, so this is an execution reminder, not a card.

**Change.** One note in the solver's pandas notes (shown to every task, no qfref change, no router rebuild): a one-step
change has one value fewer than its levels; compute it as its own series and do not dropna the levels table on the
change column, so level counts and statistics use every level, unless the task defines its sample as the rows that
have both. Not yet through a paid run.

## Investigated and not changed

- **structured-note-risk** (year/day scale): `garch_vol` was reported daily (0.0163 vs 0.2587 = x sqrt(252)) and
  `n_options` rounded to 14 (14.18 expected), but `note_es_99` also fails: the reference ES / VaR ratio is exactly
  phi(z)/alpha = 2.665, i.e. the reference multiplies VaR rather than sigma by phi(z)/alpha; the model's normal ES is
  the textbook value. The task cannot pass without copying that, so it is out of scope.

## Paid targeted run (2026-12-07)

`bench/runs/tgt-v20113-{a,b}-20261207` (7 tasks each, `LAMUIR_STORE=store/router-v20113.db`) and
`tgt-v20112-{a,b}-20261207` (the two targets, default router graph). v20113: 4/7 and 5/7.

| Task | v20113 a | v20113 b | v20112 a | v20112 b |
|---|---|---|---|---|
| event-study-earnings | FAIL 32/34 (KP test stats) | PASS | FAIL 31/34 (KP test stats) | PASS |
| double-sort | FAIL 4/8 | FAIL 4/8 | FAIL 1/8 | FAIL 4/8 |
| barrier-garch-var, dcc-garch-portfolio-var, evt-pot-var, standard-var-methods | PASS x4 | PASS x4 | | |
| dupire-local-vol | FAIL 65/68 | FAIL 66/68 | | |

What this run shows, and what it does not:
- **Sort card:** attached to double-sort in both v20113 runs; both runs used a conditional sort and emitted more
  months (695, against 609 in v20111). This is an observed change of behaviour. It does not show that the sort is now
  implemented correctly in every respect, and the task still fails.
- **Bucket count:** the statement gives none (all 33 lines read). The runs chose terciles with a top-30% cut (v20113,
  both), quintiles and deciles (v20112). The grader uses 5 x 5. A "default to 5 x 5 when unstated" rule was considered
  and **rejected**: it was prompted by this grader's hidden choice after seeing it, and a common convention is not a
  default for every task. The card instead lists the four choices of a sort (conditioning, bucket count per
  dimension, breakpoint sample, weights), says to take each from the task or its named method, and to state any
  assumption made, with no bucket count treated as the one correct answer. double-sort is no longer a target.
- **Grid check:** event-study passed once and failed once in each version; the grid hint never fired (the model wrote
  the event date in every run). Its benefit is not verified by these runs. Both failures were the Kolari-Pynnonen
  test statistics.
- **Router graph:** all four package tasks had their routes accepted in both runs. The integration is verified; a
  pass-rate gain is not shown.
- dupire's failures differ between runs and are not explained by these runs; not pursued.
- An earlier note (in the review that set these targets) treated "the statement requires 5 x 5" as known; the full
  statement has no such requirement, so that target is withdrawn.

After the run, the card's last caution was rewritten as above (no other card text changed) and
`store/router-v20113.db` was rebuilt; routes for structured-note-risk and evt-pot-var match all 280 manifest hashes.
That wording change has not been through a paid run.

- **binance-btc-participation-tca:** not one cause. The NaN-text hint was correct; in reacting to it the model also
  blanked real zeros (`eligible_trade_qty` of an empty bucket), and the fills, remaining quantity and checkpoints are
  wrong independently. Shelved.

## Status

The targeted round is closed. Kept: the grid check, the sort card and the levels/changes note (general, with the limits above).
Reliability scan over seven runs (132 task runs): no environment fault, no non-zero agent exit, no rejected route, no
check module that failed to load, and no legal column deleted by the column check.

## Confirmation runs with change 4 (tgt-v20114-c/d-20261208, 5 tasks × 2)

Note: runs a and b did not have change 4; runs c and d did, with the first, unscoped draft of it. Both sets ran the first draft of the forward_start wording. None of the four runs used the final code.
Fair summary: in targeted reruns during v20114 development, barrier and cliquet passed 4 of 4, bl-regime-hmm and kelly 3 of 4, and brinson 2 of 4. Some earlier failures did not recur and some failures remain. The final frozen version still needs a full run.

Totals over all four v20114 targeted runs (a–d):

| task | passed |
|---|---|
| barrier-garch-var | 4/4 |
| cliquet-ratchet-pricing | 4/4 |
| bl-regime-hmm | 3/4 |
| kelly-var-sizing | 3/4 |
| brinson-sector-attribution | 2/4 |
| etf-overlap-redemption-pressure | 0/2 (not rerun in c/d) |

What the remaining failures did:
- **brinson c:** the snapshot keys were now right. This time portfolio_return was 0.070 instead of 0.208, while all effects passed. The effects sum to about +0.010, yet active_return was −0.125, so the run's own Brinson identity was broken.
- **bl-regime-hmm c:** the same wrong fit as in v20113 (bear, 0.2614, 11 iterations). The EM loop updated `P_new`/`pi_new`, but the E-step kept reading `log_P`/`log_pi`, computed once before the loop. The attached card gaussian_regime_hmm already says this (line 72: "recomputed ... at the start of each iteration"); the model ignored it. The output holds no transition matrix, so no output check can see it.
- **kelly d:** the same mode as v20113. The two schemes used different shocks and a pooled Sharpe, so sharpe_full ≠ sharpe_var. The card already covers both points.

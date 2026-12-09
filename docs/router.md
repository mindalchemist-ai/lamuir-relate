# Relate router (graph v2)

Design note for the router (`lamuir_router/`, router version `r3`), written while it was built into agent versions v20110 and v20111. The submission version v20114 runs the same router on its own store, `store/router-v20114.db` (built from `bench/versions/v20114/qfref`, 216 cards).

An earlier card graph (v1, not in this repo) answered "which cards are near this task". Its own evaluation
found no retrieval gain over Lamuir's keyword selection. v2 asks a different question:
**what does the model need in front of it to execute this task correctly?** The answer is a *method package*:
when the method applies, the parameters it needs (with quoted task sentences, not decided values), the tested functions to call, and the checks with what to do
when they fail. The graph selects and connects; the package text instructs.

## One source

`lamuir_router/build.py` reads the qfref package the solver ships with (`LAMUIR_QFREF`, default
`bench/versions/v20111/qfref`; v20110 is the frozen previous candidate): 215 cards (2 of them retired by the merge: kept as files, not matched), `index.json`, `rag_index_v1.json`, `entries/graph_packages.json`
and the qfref Python modules. Card text in the graph is the text the model sees.

Version chain: the build stores a **manifest** (sha256[:16] of every file of the qfref package: cards, index, method
packages, all Python modules including `_trace.py`); `corpus_hash` is the hash of that manifest. The router refuses
to route if any file on the host differs from the store (stale store). Each route carries the manifest, the hash of
the task statement and the hash of its own text. Inside the container the solver re-checks all three and uses the
package **all or nothing**: on any problem it keeps the card selection it would have made without the route. When it
uses the package it only adds cards, never removes one (see SUPERSEDES below), and writes
`/tmp/trace/graph_route_status.json` (accepted or not, and why).

## Schema (`store/router.db`)

| Node | From | Layer (viewer column) |
|---|---|---|
| `Task` | the 86 tasks of the v20102 baseline run | 0 |
| `Method` | `kb` cards | 1 |
| `Concept` | cards whose id contains "convention", plus `arch_conventions`, `var_es_return_series`, `estimator_variants` | 2 |
| `APIRef` | `api` and `library_reference` cards (collapsed in the viewer) | 2 |
| `Snippet` | public functions of the qfref modules a package names; `kind` = `compute` or `check` | 3 / 4 |
| `Term` | package trigger phrases (seeding only, never drawn) | – |

Reclassified by hand: `provided_script_convention_audit` → Method (an audit procedure). Mixed cards keep one kind
and a `reclass_note`.

| Edge | Meaning |
|---|---|
| `REQUIRES {source, when, provides, use_if}` | from `index.json` requires, and package `requires_methods` (Method → Method, kept only if `when` matches the task). A data dependency, not a recipe: `provides` says what the linked method produces for this one, `use_if` when it is needed ("the task does not provide the standardized residuals; if it does, use them and do not refit") |
| `SUPERSEDES {scope: 'when_both_match'}` | `index.json` supersedes, after an audit (2026-12-06, [supersedes-audit-2026-12-06.md](supersedes-audit-2026-12-06.md)): **none left**. A first pass kept 3 of 24; a card-by-card comparison showed each older card still held content the newer one lacks, so all were withdrawn. The keyword selection of 15 of the 86 tasks now attaches more cards (2.7k–53k more characters). The schema keeps the edge type for future entries, which must merge the older card's unique content first. The keyword selection drops the older card when the newer one also matched, so this is **not** a global retirement and no card is marked inactive. The graph package follows a narrower rule: it is rejected if one of its own cards is superseded by an attached card, and it never removes an attached card even if a package card supersedes it (example: standard-var-methods keeps `parametric_var_es`, which holds the Student-t VaR the task needs, next to the backtest card) |
| `REPLACES` | `index.json` replaces: recorded only; the solver does not act on it |
| `REQUIRES_PARAMETER {param, why, rules, from_fields}` | Method → Concept: a parameter the method needs (a stable fact about the method or function contract). The value is **not** stored or decided in the graph: `rules` only find sentences that may bear on it; `from_fields` declares parameter-file fields whose meaning and conversion are known (alpha = 1 − backtest_level) |
| `IMPLEMENTED_BY {call, returns, when, condition, contract}` | Method → Snippet(compute); `condition` says when the function applies (e.g. normal innovations only) and is printed right above the calls; `contract` states the inputs the call assumes (units, alignment, fixed vs expanding window), printed under the call as `inputs:` |
| `VALIDATED_BY {call, when, condition, contract}` | Method → Snippet(check) |
| `ON_FAIL {match, action, kind}` | Snippet(check) → card: where to go when a check reports this kind of problem. `kind` = `contract` (the call's own contract is broken: printed "must fix") or `diagnostic` (a hint that depends on the task's objective: printed "diagnostic") |
| `CALLS` | Snippet → APIRef, found in the function source |
| `TAGGED` | Method → Term |

Runs live in a separate store (`store/runs.db`) so a rebuild of the knowledge graph never touches them, and a run
passing never marks knowledge as "good".

| Run edge | Evidence | Source |
|---|---|---|
| `RETRIEVED` | the router's Cypher returned it (host) | `cfg/graph_route.json` |
| `PREPARED` | named in the package the router wrote (host) | `cfg/graph_route.json` |
| `INJECTED` | the same, only if the solver accepted that exact route and put it in the model's first message | `trace/graph_route_status.json` (solver) |
| `REFERENCED {cells, method:'text match'}` | the model's code mentions it from qfref; a heuristic (no alias / comment / string handling) | `trace/mini.traj.json` |
| `EXECUTED {calls, raised}` | the model's code called it directly in the sandbox | `trace/qfref_calls.jsonl` (v20110+) |
| `CHECKED {history, last_status, msg}` | a check was called directly: every call's status (clean / warnings / errors / exception) | `trace/qfref_calls.jsonl` |
| `OF_TASK` | the task; pass / reward / tests on the Run node (`passed` is null when there is no grade) | `result.json` (QF-Bench grader) |

The call log records only the outermost qfref call: `rolling_garch11_forecasts` runs `check_garch_fit` on every
window, but that is not logged as a check call. A missing CHECKED edge means "not called directly", not "never ran".

## Routing (`lamuir_router/route.py`)

1. Read `instruction.md` plus the small text files in `environment/data` (≤ 20 KB; the agent sees them too).
2. Trigger phrases are matched as phrases in the raw text (punctuation kept: "10-K" must not match "N = 10, K = 3",
   and a hyphen matches only a hyphen or dash, never a space, so "10 k values" is not "10-K"). A trigger is set aside
   only when a ban is aimed at the method itself, right before the phrase ("do not fit GARCH", "without a GARCH model",
   "instead of GARCH"); "do not demean returns before fitting GARCH" bans a step, not the method, and a contrast
   ("unlike a GARCH model") is not a ban: when the scope is unclear the candidate stays and the model decides. This
   applies to the seed match only: a banned method can come back as a linked method, and then the ban sentence is
   printed next to it ("The task says: "Do not fit GARCH." It is listed only through the link above; follow the task.").
3. **Candidates, not one primary.** Every package whose trigger phrases occur is a candidate. Up to 3 get a full
   package; beyond that, priority decides which are shown in full. The others are not dropped: each is listed with its
   purpose, when it applies and its functions, marked "summary only for length (not judged inapplicable)", and one that
   a full candidate links to is shown in full as a linked method, so a dependency is never cut off. The header says the
   packages are references, not a plan. (Before: one primary method; a task with two independent sub-tasks lost the
   second package.)
4. Expand by purpose: `REQUIRES*1..2` linked methods whose `when` matches, each printed with what it provides and when
   it is needed ("Linked from [1]: provides …; needed only if …"); `REQUIRES_PARAMETER`, `IMPLEMENTED_BY`,
   `VALIDATED_BY`, `ON_FAIL` for each candidate. Every query is logged with parameters and row count.
5. Each `REQUIRES_PARAMETER` parameter is listed with why the method needs it. The router does **not** decide a
   value from the task wording (rules written on these 86 tasks would overfit their phrasing, and a wrong value at the
   top of the prompt does more harm than a missing one). Instead it quotes, in full, the sentences that may bear on the
   parameter, with file and scope (e.g. `[in-sample]` / `[forecast]`), marked as candidate evidence that is neither a
   decision nor the full requirement. A quote is the whole sentence (whitespace aside), or for a very long sentence a
   window starting up to 160 characters before the match, so a negation or condition in front stays visible. A sentence
   is quoted only if it also matches the rule's `context` (so "a₀ = 0.05" is not quoted for the tail probability and
   "losses ≥ VaR" in an ES definition is not quoted for the violation rule). JSON inputs are never searched as text.
   A value is filled only from a declared parameter-file field with a declared conversion (today: alpha from
   `backtest_level`, `backtest_confidence` or `backtest_alpha`). Status: **filled**, **evidence** or **no evidence**
   ("the router found no sentence about it"; never "not stated in the task"). Calls keep `<param>` for every parameter
   that is not filled.
6. A function's applicability condition is printed on the line right above its calls ("apply only if the task's GARCH
   uses normal (Gaussian) innovations; for Student-t … use arch_model(..., dist='t')"), so the calls never read as an
   unconditional recommendation. Each call's input contract follows it (`inputs: loss and VaR in the same units and
   aligned …; loss = -return only if the task's series are returns`), so no unit or sign convention is hidden in a
   call template. Each `ON_FAIL` hint carries its kind ("must fix" / "diagnostic").
7. Package text from a fixed template, with a **target** budget of 8000 characters for the method packages only (the
   solver's existing reference block comes on top and has no budget). It is not a hard cap: when one full candidate
   is left, its linked packages and summaries are kept even if the total stays over (none of the 86 tasks or the
   probes does). To fit, first fewer quotes (all → one per scope → none, with
   a "N more sentence(s) found" note), then fewer full packages. Applicability, conditions, input contracts, failure
   hints and limits are never trimmed (tested).

Known limit: the package is added on top of the solver's existing reference block (≈ 97k characters for
evt-pot-var); the existing block has no overall budget. Cards are de-duplicated, but a unified budget across the
solver's retrieval paths is not implemented (changing it would change every task, routed or not).

## Offline results (no model calls)

`python3 eval/router/eval_router.py` (exit 1 on any mismatch) over the 86 tasks, against `eval/router/gold.json`.
The labels were written by the same developer who wrote the packages and rules, from the task statements; this is a
**regression check of the router against the developer's expected routes**, not evidence of accuracy on unseen tasks
and not evidence that a package helps the model.

- candidate set and first candidate agree on 86/86 (12 tasks get a package, 74 get none; evt-pot-var and
  dcc-garch-portfolio-var get 3 candidates each);
- 41 required parameters across the 12 routed tasks: status as expected (1 filled from a parameter file, 20 with
  quotes, 20 with none), the filled value converted as expected, the expected key phrases quoted, all 34 quotes found
  verbatim in the file they name, and every parameter not filled from a field still a `<param>` in its calls; no
  package over budget.

This shows consistency on the development set (the same 86 tasks the rules were written on); it says nothing about
new wording. That is the reason values are no longer filled from wording.

**Robustness probes** (`python3 eval/router/robustness.py`, part of `make route-eval`, exit 1 on failure): 16
synthetic task statements outside the 86, checking behaviour rather than labels: a negated method is not a candidate
(two wordings); two independent sub-tasks both get a package; provided standardized residuals link GARCH only with its
"do not refit" condition; dollar P&L gets no hidden return-to-loss conversion; Student-t innovations get the
Gaussian-only condition right above the calls; an expanding window is told the rolling function is fixed-window; a
task outside the graph gets no package; "10 k values" is not a 10-K; a renamed parameter field is not converted and the
declared one is; a ban on a preprocessing step keeps the method; a contrast keeps the candidate; a banned method that
comes back through a link carries the ban sentence; a candidate past the full-package limit that another candidate
needs is shown in full. 15 behave as expected; one is reported as a **known limit**, not hidden: a method named only
by its long form ("generalized autoregressive conditional heteroskedasticity") is not found. Results in `eval/router/robustness_results.json`. These are written by the same
developer, so they test stated behaviour, not unseen-task accuracy.

Bugs found by these checks and fixed, each with a test in `tests/test_router.py`: "10-K" matched "N = 10, K = …";
"strictly above u" read as the VaR violation rule; and, from the Codex review, the ES condition "≥ Historical VaR"
read as the POT exceedance rule, "backtest violations use strict greater than" missed, the optimizer start
"a₀ = 0.05" read as the backtest level, the 95% valuation level read as the backtest level, a negated phrase read as a
statement, `strict=<rule>` never filled, and `forecast_var` presented without saying it is a variance.

The solver side is checked by `make solver-check` (in the agent image): no route / no package / changed module /
changed method packages / missing file / other task / edited text / no manifest / superseded package card → package
not used and the card selection unchanged; and on the 12 routed tasks with the real keyword selection: package
accepted, first, and no card removed.

## Trace viewer (`docs/trace/`)

`make viz-export` exports both stores (`lamuir_router/export_viz.py`) and `make viz` serves `docs/trace/` on :8766. The page loads them
into Relate WASM and, for one run, draws only what Cypher returns, in eight steps: task, query, decide, inject,
code, executed, check, grade. A step without its record says so ("no record"). "Inject" is shown as done only
when the solver's record says it accepted that route; an offline or rejected route is shown as prepared, not sent.
Code mentions (text match) and direct calls (call log) are separate steps. ON_FAIL edges light up only when a
check's reported problem matches them, labelled as suggested next steps. A run routed with another graph version is
flagged. Only the QF-Bench grader is presented as a claim about correctness; a missing grade is "not graded".

## Commands

```bash
make router        # uses the committed store/router-v20114.db; builds it from bench/versions/v20114/qfref only if missing
make route-eval    # 86-task offline routing check + robustness probes (exit 1 on any failure)
make solver-check  # the solver's all-or-nothing acceptance, in the agent image
python3 -m lamuir_router.route --task-dir <QF-Bench task> --print
python3 -m lamuir_router.runs <run dir>        # import a finished run
make viz-export RUNS=<run dir>
```

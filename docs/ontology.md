# Ontology and graph design

This is the design of the graph that drives the Lamuir quant coding agent: what each node and edge type means, where
its values come from, the rules the graph keeps, and why it is modelled this way. Mechanics (matching, budgets,
rendering) are in [router.md](router.md).

Counts below were written for agent version **v20111** (215 cards, 5 method packages). The submission version v20114
ships 216 cards in `store/router-v20114.db` (`make graph-stats` prints its live counts), exported to
`docs/trace/data/graph.json`.

## 1. What the graph is for

A QF-Bench task is a finance coding problem graded by hidden tests. The agent (NVIDIA Nemotron 3 Super 120B) fails
mostly on conventions, not on code: the wrong loss sign, a GARCH fitted on percent instead of decimal returns, a
backtest that counts `>=` where the task means `>`. The knowledge to avoid this exists in 215 cards and in a small
Python package (`qfref`) of reference functions and checks. Before the graph, the agent got cards by keyword match:
a flat list, no order, no statement of which function to call, what it assumes, or what to do when a check fails.

The graph answers one question per task, before the model starts: **which methods apply, what each one needs, which
function computes it under which input contract, which check validates it, and where to go when the check fails.**
The answer is printed as a method package in the model's first message. The graph never answers the task itself.

## 2. Two graphs, kept apart

| Store | Contents | Built from | Rebuilt by |
|---|---|---|---|
| `store/router-v20114.db` | the **knowledge graph** (this document) | the agent's `qfref` package: `entries/*.md`, `entries/index.json`, `entries/graph_packages.json`, module source | `make router` |
| `store/runs.db` | **run evidence**: what a run retrieved, injected, called and checked | run folders (`cfg/graph_route.json`, `trace/*`, `result.json`) | `python3 -m lamuir_router.runs` |

Runs live in their own store on purpose: rebuilding knowledge never touches evidence, and a run passing never marks
a piece of knowledge as "good". Pass/fail is a property of a Run, linked to a Task; it is not written back to Methods.

## 3. Node types (knowledge graph)

| Label | Count | Key | Main properties | Comes from |
|---|---|---|---|---|
| `Task` | 86 | `task:<name>` | `statement_hash` | the 86 tasks of the baseline run (task text is read at route time, not stored) |
| `Method` | 114 | card id | `title`, `line`, `hash`, `added_in`, `package` (if it heads a method package), `priority` | `kb` cards: a procedure (fit a GARCH, backtest VaR coverage, parse a Form 4) |
| `Concept` | 16 | card id | same | convention cards (units, annualisation, FX quote direction, estimator variants …): facts a method depends on but does not compute |
| `APIRef` | 85 | card id | same | `api` and `library_reference` cards: what a library function does (numpy, scipy, arch …) |
| `Snippet` | 39 | `module.function` | `kind` = `compute` (36) or `check` (3), `module`, `name` | public functions of the `qfref` modules a package names |
| `Term` | – | phrase | – | package trigger phrases; used only to seed a route |
| `Meta` | 1 | `meta` | `corpus_hash`, `packages_hash`, `manifest`, `qfref` | identity of the build; the router refuses a stale store |

Why Method, Concept and APIRef are separate labels although all three are cards: they answer different questions in a
route. A Method is something to *do*, a Concept is something to *decide* (a unit, a sign, a convention), an APIRef is
something to *look up*. The router expands Methods, asks Concepts for parameters, and never seeds from an APIRef.
Card kinds come from the card's own type; one card was reclassified by hand (`provided_script_convention_audit` →
Method) and mixed cards carry a `reclass_note`.

## 4. Edge types (knowledge graph)

| Edge | Count | From → to | Properties | Meaning |
|---|---|---|---|---|
| `REQUIRES` | 71 | Method → Method / Concept / APIRef | `source`, `when`, `provides`, `use_if` | a data dependency: the target produces something this method consumes (`provides`), needed only under `use_if`. Followed 1–2 hops, and only if `when` matches the task text |
| `REQUIRES_PARAMETER` | 11 | Method → Concept | `param`, `why`, `rules`, `from_fields` | a parameter the method cannot run without (alpha, loss sign, threshold rule, units). The graph stores **which** parameter and **where evidence may be**, never the value |
| `IMPLEMENTED_BY` | 7 | Method → Snippet(compute) | `call`, `returns`, `when`, `condition`, `contract` | the function that computes the method; `condition` = when it applies, `contract` = what its inputs must be |
| `VALIDATED_BY` | 3 | Method → Snippet(check) | `call`, `when`, `condition`, `contract` | the check to run on the result |
| `ON_FAIL` | 6 | Snippet(check) → card | `match`, `action`, `kind` | where to go when a check reports this problem; `kind` = `contract` (must fix) or `diagnostic` (depends on the task's objective) |
| `CALLS` | – | Snippet → APIRef | – | library functions found in the snippet's source |
| `TAGGED` | – | Method → Term | – | seeding only |
| `SUPERSEDES` | **0** | Method → Method | `scope` | kept in the schema, empty: see §6 |
| `REPLACES` | – | card → card | – | version lineage, recorded only |

### Method packages

A method package is not a separate node type: it is the sub-graph rooted at a Method whose `package` property is set,
declared in `graph_packages.json` and loaded into the edges above.

| Package | Root method | Parameters (`REQUIRES_PARAMETER`) | Linked methods (`REQUIRES`) |
|---|---|---|---|
| `pkg_garch11` | `garch_fit_algorithm` | scale, mean, innovations, volatility_used | – |
| `pkg_var_backtest` | `method_var_backtest_coverage` | strict, alpha | – |
| `pkg_filings` | `filing_state_and_context` | units | – |
| `pkg_evt_pot` | `method_evt_pot_tail_risk` | threshold_rule, exceedance, loss_sign | GARCH fit (if the task filters losses with GARCH), VaR backtest (if it backtests) |
| `pkg_dcc` | `method_dcc_garch` | dcc_loglik | GARCH fit, VaR backtest |

A route through one package, as the router's Cypher walks it (simplified from `lamuir_router/route.py`):

```cypher
// seed: methods whose trigger phrases occur in the task text
MATCH (m:Method)-[:TAGGED]->(t:Term) WHERE t.name IN $hits AND m.package IS NOT NULL RETURN m
// linked methods, 1–2 hops, kept only if the edge's `when` matches the task
MATCH (m:Method {id:$id})-[rs:REQUIRES*1..2]->(s:Method) WHERE s.package IS NOT NULL RETURN s, rs
// what the method needs, how to compute it, how to check it, what to do on failure
MATCH (m {id:$id})-[d:REQUIRES_PARAMETER]->(c) RETURN d.param, d.why, d.rules, d.from_fields
MATCH (m {id:$id})-[e:IMPLEMENTED_BY]->(s:Snippet) RETURN s.name, e.call, e.condition, e.contract
MATCH (m {id:$id})-[v:VALIDATED_BY]->(k:Snippet) RETURN k.name, v.call
MATCH (k {id:$id})-[f:ON_FAIL]->(t) RETURN f.match, f.action, f.kind, t.id
```

Example, evt-pot-var (from `eval/router/routes/evt-pot-var.json`): the text hits "GARCH-EVT", "GPD", "Kupiec",
"conditional coverage" … → candidates `method_evt_pot_tail_risk`, `method_var_backtest_coverage`,
`garch_fit_algorithm`; the last two are also reached from the EVT method through REQUIRES, printed with what they
provide ("conditional volatilities and standardized residuals") and when they are needed ("only if the task filters
losses with GARCH and does not provide them") → parameters (threshold_rule, exceedance, loss_sign, strict, alpha, …)
listed with the task's own sentences quoted as evidence → calls such as
`v = violations(loss=<loss>, var=<var_forecast>, strict=<strict>)` and `conditional_coverage(v, alpha=<alpha>)`, each
with its input contract → checks `check_backtest(res, v)` and `check_garch_fit(fit, r)` → ON_FAIL: if
`check_backtest` reports a label-alignment problem, go back to `method_var_backtest_coverage` (must fix: pandas
aligned `v[:-1]` with `v[1:]` by label); if `check_garch_fit` reports a units problem, go to `arch_conventions`.

## 5. Run evidence (`store/runs.db`)

| Node / edge | Meaning | Evidence |
|---|---|---|
| `Run` | one task in one run: `passed`, `reward`, tests, agent version | `result.json` (QF-Bench grader) |
| `RETRIEVED` | the router's Cypher returned this node | `cfg/graph_route.json` (host) |
| `PREPARED` | the node is named in the package the router wrote | `cfg/graph_route.json` |
| `INJECTED` | the solver accepted the package and put it in the model's first message | `trace/graph_route_status.json` |
| `REFERENCED` | the model's code mentions it (text match, a heuristic) | `trace/mini.traj.json` |
| `EXECUTED {calls, raised}` | the model's code called the function in the sandbox | `trace/qfref_calls.jsonl` |
| `CHECKED {history, last_status}` | a check was called, with each status | `trace/qfref_calls.jsonl` |
| `OF_TASK` | Run → Task | – |

The ladder RETRIEVED → PREPARED → INJECTED → REFERENCED / EXECUTED / CHECKED separates "the graph knew" from "the
model saw" from "the model used". Each step has its own evidence file, so a gap (prepared but not injected, injected
but never called) shows where a route was lost.

## 6. Design rules and why

1. **Every node and edge comes from a file that exists.** Cards, `index.json`, `graph_packages.json`, module source.
   Nothing is generated by a model at build time. `Meta.corpus_hash` ties the store to its inputs.
2. **The graph says what is needed, not what the answer is.** `REQUIRES_PARAMETER` names a parameter and the
   sentences that may bear on it; it does not decide the value. Rules written on these 86 tasks would overfit their
   wording, and a wrong value at the top of the prompt does more harm than a missing one. A value is filled only from a
   declared parameter-file field with a declared conversion (alpha = 1 − `backtest_level`).
3. **Conditions and contracts travel with the call.** A function is never printed without the condition under which
   it applies and the input contract it assumes. These lines are never trimmed for length.
4. **Candidates, not one answer.** All matching packages are candidates; the header says they are references, not a
   plan. A task with two sub-problems keeps both.
5. **A ban must target the method.** "Do not fit GARCH" sets the GARCH seed aside; "do not demean before fitting
   GARCH" does not. A banned method that comes back through a link is shown with the task's ban sentence.
6. **No automatic retirement.** An audit (2026-12-06, [supersedes-audit-2026-12-06.md](supersedes-audit-2026-12-06.md))
   found that every "older" card still held knowledge the newer one lacked, so all 24 `supersedes` were withdrawn.
   Same-topic cards are now merged by hand into one card (v20111: `evt_pot_gpd`, `bump_and_revalue`); the retired card
   keeps its file, has `match` emptied and `merged_into` set, and is checked never to be attached or read
   (`eval/cards/trace_check.py`).
7. **Evidence is not knowledge.** Runs are stored apart and never change the knowledge graph.

## 7. Invariants and where they are checked

| Invariant | Check |
|---|---|
| store matches its inputs (hash), else the router refuses | `route.py` stale-store check; `tests/test_router.py` |
| no `SUPERSEDES` edge | `tests/test_router.py` |
| conditions, contracts, `ON_FAIL` and limits survive any budget | `tests/test_router.py` |
| ban scope (method vs step), hyphen/phrase matching, links shown in full | `tests/test_router.py`, `eval/router/robustness.py` (16 probes) |
| expected candidates on all 86 tasks | `eval/router/eval_router.py` (`make route-eval`, 86/86) |
| the solver accepts the package inside the agent image | `tests/solver_route_check.py` (`make solver-check`) |
| no run attached or read a retired card | `eval/cards/trace_check.py` |

## 8. How Relate is used

- Both graphs are embedded Relate stores (`relate-db`, Cypher), one directory each under `store/`; no server.
  `store/router-v20114.db` is committed so a clone can query it without rebuilding.
- The router runs Cypher against `store/router-v20114.db` on the host before the agent starts; every query is logged with
  its parameters and row count in the route record.
- The trace viewer (`docs/trace/`, `make viz`) loads Relate in the browser (WASM) and shows the knowledge graph with each run's
  evidence ladder on top of it.

## 9. Extending the graph

To add a method package: write or pick the root `kb` card; add an entry to `graph_packages.json` with `triggers`,
`applies_when`, `requires_parameter` (param, why, evidence rules), `entry` (call, condition, contract), `checks`
(call, on_fail with kind) and `limits`; add the gold candidates to `eval/router/gold.json`; then `make router`,
`make route-eval`, `make test`, `make solver-check`. To merge two same-topic cards: move the knowledge, copy the
triggers, set `merged_into`.

## 10. Known limits

- Only 5 methods have packages; the other 109 Methods are reached through the agent's keyword retrieval, not routed.
- The package is added on top of the solver's existing reference block, which has no overall budget.
- `REFERENCED` is a text match and can miss aliased calls; a missing `CHECKED` edge means "not called directly",
  since nested checks are not logged.
- Single runs at temperature 0 on a development set: one task flipping is not evidence by itself.

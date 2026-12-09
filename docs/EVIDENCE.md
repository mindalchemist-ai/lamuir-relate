# Evidence: where every number comes from

Every figure in the README and the story demo maps to a file in this repository or to a Cypher query on the committed
store. Commands run from the repository root after `pip install -r requirements.txt`.

## The graph

| Claim | Check it with |
|---|---|
| 369 nodes, 126 relationships | `make graph-stats` (`demo/inspect_store.py`) |
| Method 115, Task 86, APIRef 85, Snippet 39, Term 27, Concept 16, Meta 1 | `make graph-stats` |
| REQUIRES 71, TAGGED 27, REQUIRES_PARAMETER 11, IMPLEMENTED_BY 7, ON_FAIL 6, VALIDATED_BY 3, REPLACES 1 | `make graph-stats` |
| 216 knowledge cards, all of them nodes | 115 Method + 16 Concept + 85 APIRef = 216; `meta.cards` in `docs/trace/data/graph.json` |
| 17 methods wired with relationships, 5 heading a method package | `make graph-stats` (last line) |
| "Kupiec" → VaR coverage tests → `alpha`, `strict` | `make graph-stats` (the path at the end) |
| The 5-row "ask the graph" result | the snippet in the README |
| The 19-query briefing takes a few milliseconds | `python3 demo/briefing.py`: per-query times and total on the showcase task |
| The story demo's live scene: 6 `ON_FAIL` rows in the graph, 5 on this route | computed live by Relate WASM in the tab (`docs/relate-explorer/`); on disk: `make graph-stats` (ON_FAIL 6) and the README's "ask the graph" query (5 rows) |
| Opening scene: over 1,006 trading days a 99% limit allows for about 10 breaches; the textbook (normal) model had 25, the routed run's GARCH-EVT model 12 | cells 4 and 7 of `run:full-v20114-20261208/evt-pot-var` in `docs/trace/data/graph.json` (`Method normal: violations = 25`, `Method garch_evt: violations = 12`, `Number of forecast days (T = N - W): 1006`); 1% of 1,006 ≈ 10 |
| The live explorer reports 369 nodes and 126 relationships | `docs/relate-explorer/data/graph.json`, the graph export the browser loads |
| Store pinned by a hash chain | `Meta` node (`corpus_hash`, `manifest`); `bench/freeze-v20114.json`; [router.md](router.md) |

## The showcase task (`evt-pot-var`)

| Claim | File |
|---|---|
| 9 phrases found, 19 Cypher queries, 3 methods chosen, row counts identical to the recorded run | `eval/router/routes/evt-pot-var.json`; replayed live by `python3 demo/briefing.py` |
| 11 knowledge nodes retrieved, 9 put into the briefing | `run_edges` of `run:full-v20114-20261208/evt-pot-var` in `docs/trace/data/graph.json` (11 `RETRIEVED`, 9 `INJECTED`) |
| 4,036 logged calls to tested functions, none raised | same run: `EXECUTED` edges, `fit_garch11` 4,028 + `violations` 4 + `conditional_coverage` 4, `raised` 0 |
| Baseline run: 5 of 6 hidden tests | `evidence/results-by-task.csv`, column `baseline_v20102` |
| Routed run: 6 of 6 hidden tests | `bench/runs/full-v20114-20261208/evt-pot-var/result.json` |
| Before graph routing: 4 passes in 7 benchmark runs | `evidence/showcase-evt-pot-var.csv`, rows "before graph routing" (agent versions v20001 to v20102) |
| Routed through the graph: 6 runs, 6 passes | `evidence/showcase-evt-pot-var.csv`, rows "graph-routed". Four have their `result.json` in `bench/runs/`; the two v20111 runs are taken from the team's run log |

## The benchmark

| Claim | File |
|---|---|
| 12 tasks routed through the graph in the submission run | `evidence/results-by-task.csv`, `graph_route_v20114 = accepted` (from `route_state` in `docs/trace/data/graph.json`) |
| On those 12 tasks: 4 passes in the baseline run, 7 in the routed run; 3 fixed, none lost | `evidence/results-by-task.csv`, rows with `accepted`: fixed `dcc-garch-portfolio-var`, `evt-pot-var`, `sec-8k-event-alpha` |
| 74 of the 86 tasks are not routed yet (no package accepted) | `evidence/results-by-task.csv`, `graph_route_v20114 = no package` (86 − 12) |
| All 86 tasks: 57 in the baseline run, 58 in the submission run | `evidence/results-by-task.csv` (column counts); `bench/runs/full-v20114-20261208/*/result.json` |
| Same model throughout | `model` in every `result.json`; `bench/freeze-v20114.json` |

## How the evidence files were made

`evidence/results-by-task.csv` and `evidence/showcase-evt-pot-var.csv` are extracts of the team's run log (one row
per task and run; a task passes when its reward is ≥ 1 − 1e-9). Every value of the `full_v20114_20261208` column was
checked against `bench/runs/full-v20114-20261208/<task>/result.json`, and every v20113 row of the showcase file
against its `result.json`. The baseline column is the single full run of agent version v20102 (2026-12-04), with the
tasks whose container never started re-run once. Runs are single runs at temperature 0; there is no graph on/off
ablation of the same agent version.

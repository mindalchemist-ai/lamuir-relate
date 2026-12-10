# Lamuir × Relate

**Models guess. Graphs know.** An AI coding agent for quantitative finance, briefed by a Relate knowledge graph before it writes a line of code.

**[▶ Watch the 2-minute video](https://www.youtube.com/watch?v=cSBleK9rU0k)** · **[Try the live demo](https://mindalchemist-ai.github.io/lamuir-relate/)**: the real graph runs in your browser tab, no install, no key · [Run it locally in 60 seconds](#4-setup-and-run)

[![The Number That Looked Right: the story demo](docs/img/cover.jpg)](https://mindalchemist-ai.github.io/lamuir-relate/)

Lamuir turns everything it knows into a graph that ships inside the repo and runs embedded in Relate. Before the agent
writes a single line of code, the graph briefs it: which method the task calls for, which decisions that method
forces, which tested function computes it, which check proves it, and where to go when the check fails.

**The graph does not answer the task. It briefs the agent.**

**Contents:** [Why it matters](#why-this-matters) · [What it is](#1-what-lamuir--relate-is) · [Use case](#2-use-case) ·
[How it uses Relate](#3-how-it-uses-relate) · [Setup and run](#4-setup-and-run) · [Where the data lives](#5-where-the-data-lives) ·
[Results](#results) · [How it works](#how-it-works) · [Disclosures](#disclosures) · [License](#license)

---

## Why this matters

In finance, the worst bug does not crash. It runs clean and returns the wrong number.

A risk model counts the days a loss went *above* a limit. The method says strictly greater; the code says greater
or equal. A return is stored as a percent where the formula expects a decimal. Nothing errors, every test you
thought of passes, a plausible number lands in the report, and a bank sets aside its capital by it.

Large language models are fluent at writing this code and blind to these traps, because the traps are conventions,
not syntax. An expert knows them from experience: this method needs that decision made first; that function only
holds under this assumption; when this check complains, go back to there. That knowledge is a **web of
dependencies**. A pile of documents, however well searched, does not hold it. A graph does.

## 1. What Lamuir × Relate is

Lamuir already came to this hackathon with a record: **3rd of 61 teams at
[Agenthon @ NeurIPS 2026](https://www.agenthon.net/2026/results/)** (T1 Coding), tied on the same top score as the
1st and 2nd place teams. It solves real benchmark tasks end to end: read the data, write the code, run it, write the
outputs, graded by hidden tests.

For this hackathon we gave it a memory that reasons like an expert. Every one of Lamuir's 216 knowledge cards is now a
node in an embedded **Relate** graph, and the methods it relies on most are wired into the dependencies an expert
would follow. On every task, Lamuir reads the task, finds the phrases that matter, runs Cypher against the graph,
and hands the agent a **briefing** before the model starts.

## 2. Use case

**Who it is for.** Quant developers and risk teams who let AI coding agents write the numbers they report, and, by
the same pattern, any field that runs on conventions: actuarial work, tax, clinical statistics.

**The problem.** A coding agent that writes plausible, wrong numbers is worse than no agent at all, and the errors
hide in conventions nobody writes down twice.

**What it does.** For each task, the graph assembles a briefing from what the task actually says: the methods it calls
for, the decisions each method requires (with the task's own sentences pinned as evidence), the tested function to
call and its input contract, the check to run, and the next step when the check fails.

**What it delivers.**

- **The graph briefs the agent on twelve benchmark tasks. Before the graph the agent passed 4 of them; with it, 7. Three fixed, none lost.**
- **The showcase task** (extreme-loss risk on the S&P 500, "how bad can a bad day get?") passed 4 of 7 benchmark
  runs before the graph. **With the graph: 6 runs, 6 passes.**
- On that task the agent called the tested functions the graph pointed it to **4,036 times**, with no error.
- The whole briefing, **19 Cypher queries, takes a few milliseconds** on a laptop: no server, no network hop.

Every figure is mapped to a file or a query in [docs/EVIDENCE.md](docs/EVIDENCE.md).

<details>
<summary><b>In plain words</b>: the finance and project terms used below</summary>

| Term | Meaning |
|---|---|
| VaR (value at risk) | "how bad can a bad day get?": the loss a portfolio should exceed only rarely, e.g. on 1 day in 100 |
| Backtest, Kupiec test | count the days the loss really went past the VaR, and test whether that matches the promise |
| Extreme-value method (EVT, GPD) | model only the worst days, the tail, instead of all days |
| GARCH | a model of how jumpy the market is, day by day |
| Knowledge card | one page of Lamuir's expert notes: a method, a convention, or library documentation |
| QF-Bench | QuantitativeFinance-Bench, 86 finance coding tasks, each graded by hidden tests the agent never sees |
| Before / with the graph | one full benchmark run of the last agent version before the graph (v20102), and of the submitted version (v20114) |

</details>

## 3. How it uses Relate

**Mode: Directory** (embedded, no server). Store: `store/router-v20114.db/`.

**Why this mode:** Directory mode gives the agent a persistent graph that ships inside the repo and runs embedded with no server: Lamuir opens store/router-v20114.db/ read-only and briefs the agent with Cypher before the sandboxed model starts. Because the store is plain files in git, a hash chain pins it to the exact knowledge the agent ships with, and judges inspect the very graph the agent used.

Embedded is not a convenience here, it is the design: the graph is queried on the host before a sandboxed agent starts,
there is no server to deploy, and the committed directory is the exact graph the agent used.

![Follow the string: one real path through the graph](docs/img/trail.jpg)

### What the graph models: how an expert works, not what documents are about

**369 nodes, 126 relationships.** All 216 knowledge cards are already nodes; 17 methods are wired with
relationships, five of them briefed end to end (decisions, tested function, check, fallback), and the rest are ready to be wired next. The 86
`Task` nodes hold a hash of each benchmark task, so a briefing can be tied to the exact statement it read; tasks reach
the graph through the `Term`s their text contains, matched at run time.

```mermaid
graph LR
  M[Method] -->|TAGGED| T([Term<br/>a phrase in the task])
  M -->|REQUIRES| M2[Method]
  M -->|REQUIRES_PARAMETER| C{{Concept<br/>a decision}}
  M -->|IMPLEMENTED_BY| S1[/Snippet<br/>tested function/]
  M -->|VALIDATED_BY| S2[/Snippet<br/>check/]
  S2 -->|ON_FAIL| X[Method or Concept<br/>where to go next]
  M -->|REQUIRES| A[APIRef<br/>library docs]
```

| Relationship | Meaning |
|---|---|
| `(Method)-[:TAGGED]->(Term)` | a phrase in the task that calls for this method |
| `(Method)-[:REQUIRES]->(Method, Concept or APIRef)` | what it depends on: another method, a convention, or library documentation (a Concept can also `REQUIRES` the library docs it relies on) |
| `(Method)-[:REQUIRES_PARAMETER]->(Concept)` | a decision it must make first (loss sign, units, strict or not) |
| `(Method)-[:IMPLEMENTED_BY]->(Snippet)` | the tested function that computes it |
| `(Method)-[:VALIDATED_BY]->(Snippet)` | the check to run |
| `(Snippet)-[:ON_FAIL]->(Method or Concept)` | where to go when the check reports a problem |

| Nodes | | Relationships | |
|---|---|---|---|
| Method | 115 | REQUIRES | 71 |
| Task | 86 | TAGGED | 27 |
| APIRef | 85 | REQUIRES_PARAMETER | 11 |
| Snippet | 39 | IMPLEMENTED_BY | 7 |
| Term | 27 | ON_FAIL | 6 |
| Concept | 16 | VALIDATED_BY | 3 |
| Meta | 1 | REPLACES | 1 |

**A real path from the store.** The showcase task mentions *Kupiec*, the standard test of whether a risk model
was breached as often as it promised. Two hops later the graph has found the two decisions that silently break it:

```
(:Term {name: "Kupiec"})
   <-[:TAGGED]- (:Method {id: "method_var_backtest_coverage", label: "VaR coverage tests"})
   -[:REQUIRES_PARAMETER {param: "strict",
       why: "violations(...) needs strict=True (loss > VaR) or strict=False (loss >= VaR)."}]->
   (:Concept {id: "var_es_return_series", label: "VaR and ES"})

   ... and -[:REQUIRES_PARAMETER {param: "alpha",
       why: "The tail probability the coverage test is run at (0.01 for a 99% VaR)."}]-> the same Concept
```

The briefing then pins the task's own sentence to each decision (*"POT exceedances and backtest violations use strict
greater than."*) and, for `alpha`, reads the value from the task's parameter file: `backtest_level = 0.99`, so
`alpha = 0.01`.

**Search finds what sounds alike. The graph follows what the method requires.**

![Live in the browser tab: Relate WASM answers "a check failed, where do I go next?"](docs/img/live.jpg)

### Relate capabilities used

- **The embedded Python library** `relate-db`: `relate.connect("store/router-v20114.db", read_only=True)`.
- **Cypher with parameters and variable-length paths** (`REQUIRES*1..2`): 19 Cypher queries brief the agent on the
  showcase task, each recorded with its parameters and row count.
- **A second store for run evidence**: `lamuir_router.runs` records what a run `RETRIEVED`, `PREPARED`, `INJECTED`
  and `EXECUTED` as its own Relate graph, built from the run folders, so "the graph knew", "the model was told" and
  "the model used it" are three separate facts. The submission run's evidence ships as its export,
  `docs/trace/data/graph.json`.
- **Relate WebAssembly (in memory) in the browser**: the story demo runs Relate WASM live in the browser tab, on an
  in-memory copy of the same graph (369 nodes, 126 relationships): its "a check failed, where do I go next?" scene
  and its Cypher explorer compute every row in the tab, with no server (`docs/relate-explorer/`). The trace viewer
  (`docs/trace/`, `make viz`) does too, loading the same graph's methods, concepts, library docs, functions and
  checks with the submission run's evidence, and draws only what Cypher returns.
- **A hash chain**: the store's `Meta` node holds the hash of every knowledge file. Lamuir refuses a stale store,
  and inside the sandbox the agent re-checks the hashes before it accepts a briefing.

## 4. Setup and run

### a. 60 seconds, no key, no Docker

Python 3.11+.

```bash
git clone https://github.com/mindalchemist-ai/lamuir-relate.git lamuir-relate && cd lamuir-relate
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
python3 demo/briefing.py
```

Output from a fresh clone (your milliseconds will differ):

```
Task: evt-pot-var
Phrases found in the task (9): Christoffersen independence, EVT, GARCH, GARCH(1,1), GARCH-EVT, GPD, Kupiec, conditional coverage, unconditional coverage

 1. store identity                                               1 rows   2.35 ms  ok
 2. all trigger phrases                                         27 rows   0.12 ms  ok
 3. seed: methods with a package tagged by the phrases found     3 rows   0.84 ms  ok
 4. REQUIRES*1..2: methods that may supply an input              2 rows   0.28 ms  ok
 ...
14. ON_FAIL: next step when a check fails                        2 rows   0.43 ms  ok
15. REQUIRES_PARAMETER: parameters the method needs              4 rows   0.43 ms  ok
16. IMPLEMENTED_BY: callable code                                2 rows   0.07 ms  ok
17. VALIDATED_BY: checks                                         1 rows   0.05 ms  ok
18. ON_FAIL: next step when a check fails                        3 rows   0.42 ms  ok
19. trigger phrases of the methods (to show a ban next to a me   0 rows   0.08 ms  ok

19 Cypher queries, 6 ms in total, every row count matches the recorded run.
Methods chosen: method_evt_pot_tail_risk, method_var_backtest_coverage, garch_fit_algorithm
----- the briefing the agent receives -----
...
[2] VaR coverage tests - card `method_var_backtest_coverage` - candidate (the task mentions: Christoffersen independence, Kupiec, conditional coverage)
  - alpha = 0.01  (from data/params.json: confidence level of the backtested VaR: backtest_level = 0.99, so 1 - 0.99 = 0.01)
  - strict: violations(...) needs strict=True (loss > VaR) or strict=False (loss >= VaR).
      instruction.md: "POT exceedances and backtest violations use strict greater than."
Call: v = violations(loss=<loss>, var=<var_forecast>, strict=<strict>)  -> 0/1 indicator array
Check: problems = check_backtest(res, v)
  if it reports "label alignment" (must fix): pandas aligned v[:-1] with v[1:] by label. Convert to a plain numpy array before counting transitions.
...
```

The script replays the exact queries Lamuir ran in the benchmark, live against the committed store, and checks
that every row count matches the record. `--full` prints the whole briefing; `--task sec-8k-event-alpha` replays
another task the graph briefs.

### b. Ask the graph yourself

```bash
python3 - <<'EOF'
import relate
cur = relate.connect("store/router-v20114.db", read_only=True).cursor()
cur.execute("""
MATCH (m:Method {id: $id})-[:REQUIRES*1..2]->(dep:Method)
MATCH (dep)-[:VALIDATED_BY]->(check:Snippet)-[f:ON_FAIL]->(next)
RETURN dep.label AS method, check.label AS check, f.match AS if_it_reports, next.label AS go_here
""", {"id": "method_evt_pot_tail_risk"})
for row in cur.fetchall():
    print(dict(row))
EOF
```

```
{'method': 'VaR coverage tests', 'check': 'check_backtest', 'if_it_reports': 'not a probability|non-negative statistic', 'go_here': 'VaR and ES'}
{'method': 'VaR coverage tests', 'check': 'check_backtest', 'if_it_reports': 'label alignment|differ from the positional', 'go_here': 'VaR coverage tests'}
{'method': 'GARCH(1,1) fit', 'check': 'check_garch_fit', 'if_it_reports': 'check units|long-run variance', 'go_here': 'arch package GARCH'}
{'method': 'GARCH(1,1) fit', 'check': 'check_garch_fit', 'if_it_reports': 'likelihood can still be improved', 'go_here': 'GARCH(1,1) fit'}
{'method': 'GARCH(1,1) fit', 'check': 'check_garch_fit', 'if_it_reports': 'outside the parameter space|non-finite', 'go_here': 'arch package GARCH'}
```

From the extreme-loss method, two hops of dependencies, to every check those methods carry and the exact next step
for each failure. That is a recovery plan, written before the first line of code.

### c. Version note

`requirements.txt` pins `relate-db==1.2.0`, the version that wrote the store (1.5.0 refuses to open it read-only).

### d. The story demo, locally

```bash
python3 -m http.server 5172 --directory docs      # open http://localhost:5172
```

Plain HTML, CSS and JavaScript, no build step. Press Play for the narrated two-minute story, or step through it and
click any card on the evidence board. "Open the evidence board" opens a live Cypher explorer: Relate WASM, running
on an in-memory copy of the same graph in your tab. Ask it anything; it is read-only (queries that would write are
refused, and nothing you run can touch the committed store). `python3 demo/verify_queries.py store/router-v20114.db` re-runs the Cypher
behind every number on screen. Details: [docs/DEMO.md](docs/DEMO.md).

### e. More commands (no key)

```bash
make graph-stats   # node and relationship counts, plus one real path
make verify-demo   # re-run the Cypher behind every number in the story demo
make test          # 117 unit tests; tests that need a QF-Bench checkout skip without QFBENCH_TASKS
make viz           # trace viewer with Relate WASM on http://localhost:8766
```

### f. Full benchmark runs (your own key)

Provider Nebius Token Factory, model `nvidia/nemotron-3-super-120b-a12b`, key in `NEBIUS_API_KEY`. Needs Docker and
a [QuantitativeFinance-Bench](https://github.com/QF-Bench/QuantitativeFinance-Bench) checkout.

```bash
export NEBIUS_API_KEY=...
cd bench
LAMUIR_STORE="$PWD/../store/router-v20114.db" python3 scripts/run_qfbench.py \
  --qfbench /path/to/QuantitativeFinance-Bench --version v20114 --tasks all --jobs 4 \
  --graph-route .. --run-name my-full-run
```

More in [bench/README.md](bench/README.md).

## 5. Where the data lives

| Path | What it is |
|---|---|
| `store/router-v20114.db/` | the Relate store (Directory mode), committed: 369 nodes, 126 relationships |
| `eval/router/routes/*.json` | the recorded graph lookup for each of the 86 tasks: phrases, Cypher, rows, briefing, hashes |
| `docs/trace/data/graph.json` | export of the same graph plus the submission run's evidence (retrieved, injected, executed) |
| `bench/runs/*/*/result.json` | hidden-test score of each task in the cited runs |
| `evidence/` | per-task results and the showcase task's run history, mapped in [docs/EVIDENCE.md](docs/EVIDENCE.md) |
| `bench/versions/v20114/` | the agent: solver, model loop, 216 knowledge cards, the five end-to-end methods, tested functions |
| `lamuir_router/` | builds the store from the agent's knowledge, briefs a task, records runs, exports the viewer data |
| `docs/` | the story demo (GitHub Pages root), its live Relate WASM module (`docs/relate-explorer/`), the trace viewer (`docs/trace/`), design notes |

---

## Results

![The verdict](docs/img/verdict.jpg)

**The graph briefs the agent on twelve benchmark tasks. Passes went from 4 before the graph to 7 with it. Three fixed, none lost.** The three:
a multi-asset portfolio risk model (`dcc-garch-portfolio-var`), the showcase task (`evt-pot-var`), and reading
debt amounts out of SEC 8-K filings (`sec-8k-event-alpha`).

**The showcase task** (extreme-loss risk on the S&P 500) passed 4 of 7 benchmark runs before the graph.
**With the graph: 6 runs, 6 passes.** The last run before the graph passed 5 of 6 hidden tests; the submitted run passed
6 of 6.

QuantitativeFinance-Bench, each task graded by its own hidden tests; NVIDIA Nemotron 3 Super 120B on Nebius Token
Factory throughout. Sources: [docs/EVIDENCE.md](docs/EVIDENCE.md).

## How it works

```
 task statement + data ──▶ phrases matched ──▶ Cypher on the Relate store ──▶ briefing
                                                                                  │
   hidden tests ◀── outputs ◀── checks (from the graph) ◀── code (tested functions) ◀┘
```

1. **Phrases.** Lamuir reads the task and its small data files and matches the graph's trigger terms.
2. **Cypher.** It seeds the methods `TAGGED` by those phrases, follows `REQUIRES*1..2`, and collects each method's
   `REQUIRES_PARAMETER`, `IMPLEMENTED_BY`, `VALIDATED_BY` and `ON_FAIL` edges, quoting the task's own sentences as
   evidence for each decision.
3. **Briefing.** The rows become one briefing, stamped with the hash of the store, of the task and of its own text.
4. **Code.** Inside the sandbox the agent verifies the stamp, accepts the briefing all or nothing, and writes its code
   with the tested functions importable.
5. **Checks and grade.** The checks the graph named run on the results; the benchmark's hidden tests grade the
   outputs.

**Receipts from the showcase task:** 19 Cypher queries; 11 knowledge nodes returned, 9 put into the briefing; 4,036
recorded calls to the tested functions; 6 of 6 hidden tests.

![Every clue leaves a trail: from graph to grader](docs/img/brief.jpg)

Deeper: [docs/ontology.md](docs/ontology.md) (what every node and edge means, and why),
[docs/router.md](docs/router.md) (how a task is matched to the graph, evidence, the hash chain).

## Disclosures

- **Reused from before the contest:** the Lamuir agent at its base version v20102: solver, model loop, tested
  reference functions and knowledge cards. In this repo they sit inside `bench/versions/v20114/` (`solve.py`,
  `solver_agent_v205l.py`, `mini_driver.py`, `msw/`, `msw_session/`, `peek_data_v7.py`, `profile_data.py`, `qfref/`),
  with the benchmark runner in `bench/scripts/` and `bench/docker/`.
- **Built during the contest (from November 11, 2026):** the Relate graph and the code that queries it (`lamuir_router/`, `store/`); the
  run-evidence export (`docs/trace/data/`); the five end-to-end methods
  (`bench/versions/v20114/qfref/qfref/entries/graph_packages.json`), the step where the agent consults the graph and later changes
  (listed in `bench/versions/v20114/CHANGES.md`); the `--graph-route` option of `bench/scripts/run_qfbench.py`; the
  evaluations and evidence (`eval/`, `evidence/`, `bench/runs/`); the tests (`tests/`); the demos (`demo/`, `docs/`).
- **AI tools:** Claude Code (Anthropic) wrote most of the code and documentation under the authors' direction; Codex
  (OpenAI) reviewed designs and code.
- **Paid services:** Nebius Token Factory (model `nvidia/nemotron-3-super-120b-a12b`, key in `NEBIUS_API_KEY`), only
  for full benchmark runs. The demo, the graph and the tests need no key.
- **Third-party material:** numpy, pandas and scipy docstrings (BSD-3-Clause) and arch docstrings (NCSA) quoted in
  knowledge cards; Relate WASM (Apache-2.0) in the story demo and the trace viewer; QuantitativeFinance-Bench task
  sentences (CC BY-NC 4.0) in the recorded graph lookups and the demo; fonts under SIL OFL 1.1 and Apache-2.0. Details:
  [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
- **Audio:** the narration is synthesized speech generated locally with Qwen3-TTS (Apache-2.0). There is no
  third-party music and no sound effects; the narration clips are the film's only audio.

## License

MIT for the team's own work, see [LICENSE](LICENSE). Third-party material keeps its own license, including the
non-commercial CC BY-NC 4.0 benchmark excerpts: [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md), [LICENSES/](LICENSES/).

# bench: the Lamuir agent and the benchmark runner

The coding agent the Relate graph briefs, and the script that runs it on QuantitativeFinance-Bench (QF-Bench).

| Path | What it is |
|---|---|
| `versions/v20114/` | the submission version of the agent, copied whole into the agent image: `solve.py` (entry point), `solver_agent_v205l.py` (solver, including the graph-route step), `mini_driver.py` (model loop on mini-swe-agent), `qfref/` (216 knowledge cards in `qfref/entries/`, the method packages `graph_packages.json`, and the tested functions and checks the model can call). `CHANGES.md` records the last changes |
| `freeze-v20114.json` | freeze record: tree hash of `versions/v20114/` (`72a2245ae749b093`), store, router version, run configuration |
| `docker/` | the agent layer on top of QF-Bench's sandbox image, and the agent's pinned Python packages |
| `scripts/run_qfbench.py` | runs a set of tasks: builds each task's image, runs the agent with only the statement and data visible, then the task's hidden tests |
| `scripts/run_task.py` | one task |
| `runs/<run>/<task>/result.json` | the score record of each task in the runs the README cites (trajectories and logs stay local) |

## Running it (your own key)

Needs Docker (4 CPUs for some tasks), a QF-Bench checkout, and your own Nebius Token Factory API key. The model is
NVIDIA Nemotron 3 Super 120B (`nvidia/nemotron-3-super-120b-a12b`, the script's default).

```bash
export NEBIUS_API_KEY=...          # your key; never commit it
cd bench
LAMUIR_STORE="$PWD/../store/router-v20114.db" python3 scripts/run_qfbench.py \
  --qfbench /path/to/QuantitativeFinance-Bench --version v20114 \
  --tasks evt-pot-var --graph-route .. --run-name my-run
```

`--graph-route ..` routes each task through the Relate graph (the repository root) before the agent starts; leave it
out to run the agent with its keyword retrieval only. `--tasks all --jobs 4` is the full 86-task run. Results go to
`bench/runs/<run-name>/`. A run folder also keeps the key in `.secret/model.env` (mode 0600); it is git-ignored, do
not share it. A task passes when its reward is ≥ 1 − 1e-9.

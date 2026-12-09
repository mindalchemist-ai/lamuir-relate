.PHONY: quickstart graph-stats verify-demo test demo viz router route-eval solver-check viz-export

quickstart:  ## replay the graph briefing of the showcase task on the committed store (no key, no Docker)
	python3 demo/briefing.py

graph-stats: ## node and relationship counts of the committed Relate store, plus one real path
	python3 demo/inspect_store.py

verify-demo: ## re-run the Cypher behind every number in the story demo
	python3 demo/verify_queries.py store/router-v20114.db

test:        ## unit tests, no credentials (tests that need a QF-Bench checkout skip without QFBENCH_TASKS)
	python3 -m unittest discover -s tests -q

demo:        ## the story demo (docs/, the GitHub Pages root) on http://localhost:5172
	python3 -m http.server 5172 --directory docs

viz:         ## the trace viewer (Relate WebAssembly in the browser) on http://localhost:8766
	python3 -m http.server 8766 --directory docs/trace

router:      ## the router graph directory store/router-v20114.db/ (committed); rebuilt from bench/versions/v20114/qfref only if missing
	@python3 -c "import os,lamuir_router as r; raise SystemExit(0 if os.path.isdir(r.STORE) else 1)" && echo "router graph present: committed store (delete it, or set LAMUIR_STORE, to rebuild)" || python3 -m lamuir_router.build

route-eval: router ## offline routing check over the 86 QF-Bench tasks (no model calls; needs QFBENCH_TASKS)
	python3 eval/router/eval_router.py
	python3 eval/router/robustness.py

AGENT_DIR ?= $(CURDIR)/bench/versions/v20114
AGENT_IMAGE ?= vqa-agent:v20107-d2fc28b
solver-check: route-eval ## the solver's all-or-nothing package acceptance, inside the agent image (needs QFBENCH_TASKS + Docker)
	@test -n "$(QFBENCH_TASKS)" || { echo "set QFBENCH_TASKS to a QuantitativeFinance-Bench tasks/ folder"; exit 1; }
	docker run --rm -v $(AGENT_DIR)/solver_agent_v205l.py:/opt/solve.py:ro -v $(AGENT_DIR)/qfref:/opt/qfref:ro \
	  -v $(CURDIR):/repo:ro -v $(QFBENCH_TASKS):/tasks:ro --entrypoint /opt/agent/bin/python $(AGENT_IMAGE) \
	  /repo/tests/solver_route_check.py

viz-export: router ## rebuild docs/trace/data/graph.json; RUNS=<run dirs> adds run records (needs local run folders)
	python3 -m lamuir_router.runs --reset --offline-routes eval/router/routes $(RUNS)
	python3 -m lamuir_router.export_viz

"""Relate router for Lamuir (v2 graph, built from one frozen corpus).

build.py  builds store/router.db from the agent's own qfref package (cards, index, method packages, code)
route.py  turns a task folder into a method package by querying that store (run on the host, before solving)
runs.py   imports finished runs (route, solver log, trajectory, qfref call log, grade) as Run nodes
"""
import os

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
# Default: the submission version's router graph. LAMUIR_STORE selects another one (one per agent version whose qfref
# differs), e.g. store/router-v20113.db or store/router.db (built from v20111).
STORE = os.environ.get("LAMUIR_STORE", os.path.join(ROOT, "store", "router-v20114.db"))
RUNS_STORE = os.path.join(ROOT, "store", "runs.db")
# The single source of knowledge: the qfref package the solver ships with (frozen per agent version).
# Default: the submission version v20114 (bench/versions/v20114, frozen); LAMUIR_QFREF overrides it.
QFREF = os.environ.get("LAMUIR_QFREF", os.path.join(ROOT, "bench", "versions", "v20114", "qfref"))
# A QuantitativeFinance-Bench checkout is needed only for task routing and evaluation; set QFBENCH_TASKS to its tasks/.
# There is no default: None when unset. Code that needs the tasks calls qfbench_tasks(), which fails with a clear message.
QFBENCH_TASKS = os.environ.get("QFBENCH_TASKS") or None


def qfbench_tasks():
    """The QF-Bench tasks/ folder from QFBENCH_TASKS; a clear error when it is unset or not a folder."""
    if not QFBENCH_TASKS:
        raise RuntimeError("QFBENCH_TASKS is not set: export QFBENCH_TASKS=/path/to/QuantitativeFinance-Bench/tasks")
    if not os.path.isdir(QFBENCH_TASKS):
        raise RuntimeError(f"QFBENCH_TASKS={QFBENCH_TASKS!r} is not a folder; point it at a QuantitativeFinance-Bench tasks/")
    return QFBENCH_TASKS
ROUTER_VERSION = "r3"
AGENT_VERSION = os.path.basename(os.path.dirname(os.path.abspath(QFREF)))   # e.g. v20114

# Visual encoding is part of the schema (the viewer reads it from the nodes).
LAYER = {"Task": 0, "Method": 1, "Concept": 2, "APIRef": 2, "Snippet": 3, "Check": 4}

#!/usr/bin/env python3
"""Import finished QF-Bench runs into store/runs.db as Run nodes (kept apart from the knowledge graph).

For each <run_dir>/<task>/ it reads what the run left behind and records evidence of different strength
as different edges, so a view can never present a weaker kind as a stronger one:

  RETRIEVED  nodes the router's Cypher returned (host)      cfg/graph_route.json  "retrieved"
  PREPARED   cards and functions named in the package (host) cfg/graph_route.json  "entries", "parts"
  INJECTED   the same, only if the solver accepted the package and put it in the model's first message
                                                             trace/graph_route_status.json (written by the solver)
  REFERENCED the code text mentions a routed function from qfref (a text match, not a parse: a heuristic)
                                                             trace/mini.traj.json
  EXECUTED   the function was called directly by the model's code in the sandbox
                                                             trace/qfref_calls.jsonl (v20110 qfref call log)
  CHECKED    a check function was called directly: every call's ok / errors / warnings / exception, and the last status
                                                             trace/qfref_calls.jsonl
  OF_TASK    the task; the Run carries pass / reward / tests from result.json (QF-Bench's own grader; None = not graded)

A run made without the router (before v20110) has no RETRIEVED / PREPARED / INJECTED edges; a route written offline
(never run) has RETRIEVED / PREPARED only; a run of a version without the call log has no EXECUTED / CHECKED edges.
Calls made by one qfref function inside another are not in the call log, so a missing CHECKED edge does not mean a
check never ran. The Run node says which records were present.

  python3 -m lamuir_router.runs <run_dir> [<run_dir> ...]        (appends; --reset starts runs.db over)
  python3 -m lamuir_router.runs --offline-routes eval/router/routes   (route-only records, nothing executed)
"""
import argparse
import json
import os
import re
import shutil
import sys

import relate

from . import AGENT_VERSION, RUNS_STORE, STORE


def code_cells(traj_path):
    cells = []
    if not os.path.isfile(traj_path):
        return cells
    msgs = json.load(open(traj_path)).get("messages", [])
    pending = {}
    for m in msgs:
        for tc in m.get("tool_calls") or []:
            try:
                code = json.loads(tc["function"]["arguments"]).get("code", "")
            except (ValueError, KeyError, TypeError):
                code = ""
            pending[tc.get("id")] = len(cells)
            cells.append({"i": len(cells) + 1, "code": code, "output": "", "ok": None})
        if m.get("role") == "tool":
            j = pending.get(m.get("tool_call_id"), len(cells) - 1)
            if 0 <= j < len(cells):
                out = m.get("content") or ""
                try:
                    o = json.loads(out)
                    out, rc = o.get("output", ""), o.get("returncode")
                    cells[j]["ok"] = (rc == 0)
                except (ValueError, AttributeError):
                    pass
                cells[j]["output"] = str(out)
    return cells


def solver_lines(log_path):
    if not os.path.isfile(log_path):
        return []
    return [l.strip() for l in open(log_path, errors="replace") if l.startswith("[solver]")][:60]


def read_run(task_dir, run_name):
    res = json.load(open(os.path.join(task_dir, "result.json"))) if os.path.isfile(os.path.join(task_dir, "result.json")) else {}
    route_p = os.path.join(task_dir, "cfg", "graph_route.json")
    route = json.load(open(route_p)) if os.path.isfile(route_p) else None
    calls_p = os.path.join(task_dir, "trace", "qfref_calls.jsonl")
    calls = [json.loads(l) for l in open(calls_p)] if os.path.isfile(calls_p) else None
    status_p = os.path.join(task_dir, "trace", "graph_route_status.json")
    status = json.load(open(status_p)) if os.path.isfile(status_p) else None
    cells = code_cells(os.path.join(task_dir, "trace", "mini.traj.json"))
    task = res.get("task") or os.path.basename(task_dir)
    passed = res.get("passed")
    return {"id": f"run:{run_name}/{task}", "task": task, "run": run_name, "version": res.get("agent_version"),
            "passed": None if passed is None else bool(passed), "reward": res.get("reward"),
            "tests": f"{res.get('tests_passed')}/{res.get('tests_total')}" if res.get("tests_total") is not None else None,
            "route": route, "route_status": status, "calls": calls, "cells": cells,
            "solver": solver_lines(os.path.join(task_dir, "agent.log"))}


def route_state(r):
    """What happened to the package: accepted / rejected (solver record), offline (never run), no record."""
    route = r["route"] or {}
    if not route.get("primary"):
        return "no package"
    if r.get("kind") == "route-only":
        return "offline (not run)"
    st = r.get("route_status")
    if st is None:
        return "no solver record"
    return "accepted" if st.get("accepted") and st.get("route_hash") == route.get("route_hash") else "rejected"


def check_status(c):
    if not c.get("ok"):
        return "exception"
    res = c.get("result") or {}
    if res.get("errors"):
        return "errors"
    if res.get("warnings"):
        return "warnings"
    return "clean"


def evidence_edges(r, snippet_ids):
    """(rel, node_id, props) for one run."""
    out = []
    route = r["route"]
    if route and route.get("primary"):
        injected = route_state(r) == "accepted"
        for n in route.get("retrieved", []):
            out.append(("RETRIEVED", n, {}))
        named = [(n, {"as": "card"}) for n in route.get("entries", [])]
        for mid, part in (route.get("parts") or {}).items():
            named += [(e["id"], {"as": "call", "method": mid}) for e in part["entry"] + part["checks"]]
        for n, props in named:
            out.append(("PREPARED", n, props))
            if injected:
                out.append(("INJECTED", n, props))
    code = "\n".join(c["code"] for c in r["cells"])
    for sid in snippet_ids:
        _, mod, name = sid.split(".", 2)
        # a text match, not a parse: `qfref.mod.name(` / `mod.name(`, or `name(` after `from qfref.mod import ... name`
        # (a bare `items(` or the model's own `violations(` is not counted). Aliases, comments and strings are not handled.
        imported = re.search(r"from\s+qfref\." + re.escape(mod) + r"\s+import\s+[^\n]*\b" + re.escape(name) + r"\b", code)
        qual = re.compile(r"\b" + re.escape(mod) + r"\." + re.escape(name) + r"\s*\(")
        bare = re.compile(r"(?<![\w.])" + re.escape(name) + r"\s*\(")
        cells = [c["i"] for c in r["cells"] if qual.search(c["code"]) or (imported and bare.search(c["code"]))]
        if cells:
            out.append(("REFERENCED", sid, {"cells": json.dumps(cells), "method": "text match"}))
    if r["calls"] is not None:
        seen = {}
        for c in r["calls"]:
            fn = c["fn"]
            if fn not in snippet_ids:
                continue
            s = seen.setdefault(fn, {"n": 0, "raised": 0, "checks": []})
            s["n"] += 1
            s["raised"] += 0 if c.get("ok") else 1
            if c.get("result") is not None or (not c.get("ok") and fn.split(".")[-1].startswith("check")):
                res = c.get("result") or {}
                s["checks"].append({"status": check_status(c), "errors": res.get("errors", 0),
                                    "warnings": res.get("warnings", 0), "exc": c.get("exc", ""),
                                    "msg": res.get("first_error", "")})
        for fn, s in seen.items():
            out.append(("EXECUTED", fn, {"calls": s["n"], "raised": s["raised"]}))
            if s["checks"]:
                last = s["checks"][-1]
                out.append(("CHECKED", fn, {"last_status": last["status"], "errors_last": last["errors"],
                                            "warnings_last": last["warnings"], "msg": last["msg"] or last["exc"],
                                            "history": json.dumps(s["checks"])}))
    return out


def snippet_ids(store=STORE):
    con = relate.connect(store, read_only=True)
    cur = con.cursor()
    cur.execute("MATCH (s:Snippet) RETURN s.id AS id")
    ids = {r["id"] for r in cur.fetchall()}
    con.close()
    return ids


def write(records, store=RUNS_STORE, reset=False):
    if reset and os.path.exists(store):
        shutil.rmtree(store) if os.path.isdir(store) else os.remove(store)
    os.makedirs(os.path.dirname(store), exist_ok=True)
    con = relate.connect(store)
    cur = con.cursor()
    sids = snippet_ids()
    for r in records:
        route = r["route"] or {}
        cur.execute("MATCH (x:Run {id:$id}) DETACH DELETE x", {"id": r["id"]})
        cur.execute("CREATE (:Run {id:$id, task:$task, run:$run, version:$v, passed:$p, reward:$rw, tests:$t, "
                    "routed:$routed, primary:$primary, route_hash:$rh, corpus_hash:$ch, has_call_log:$cl, has_trajectory:$tr, "
                    "decisions:$dec, cypher:$cy, cells:$cells, solver:$sl, packages_text:$pt, kind:$kind, "
                    "route_state:$rs, route_problems:$rp, chosen:$chosen})",
                    {"id": r["id"], "task": r["task"], "run": r["run"], "v": r["version"], "p": r["passed"],
                     "rw": r["reward"], "t": r["tests"], "routed": bool(route.get("primary")), "primary": route.get("primary"),
                     "rh": route.get("route_hash"), "ch": route.get("corpus_hash"), "cl": r["calls"] is not None,
                     "tr": bool(r["cells"]), "dec": json.dumps(route.get("decisions", {})), "cy": json.dumps(route.get("cypher") or []),
                     "cells": json.dumps([{**c, "code": c["code"][:4000], "output": c["output"][:1500]} for c in r["cells"]]),
                     "sl": json.dumps(r["solver"]), "pt": route.get("packages_text", ""), "kind": r.get("kind", "run"),
                     "rs": route_state(r), "rp": json.dumps((r.get("route_status") or {}).get("problems") or []),
                     "chosen": json.dumps(route.get("chosen") or ([route["primary"]] if route.get("primary") else []))})
        cur.execute("MERGE (t:Ref {id:$t})", {"t": "task:" + r["task"]})
        cur.execute("MATCH (x:Run {id:$id}), (t:Ref {id:$t}) CREATE (x)-[:OF_TASK]->(t)", {"id": r["id"], "t": "task:" + r["task"]})
        for rel, nid, props in evidence_edges(r, sids):
            cur.execute("MERGE (n:Ref {id:$n})", {"n": nid})
            sets = ", ".join(f"{k}:${k}" for k in props)
            cur.execute(f"MATCH (x:Run {{id:$id}}), (n:Ref {{id:$n}}) CREATE (x)-[:{rel} {{{sets}}}]->(n)",
                        {"id": r["id"], "n": nid, **props})
    con.close()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("run_dirs", nargs="*")
    ap.add_argument("--reset", action="store_true")
    ap.add_argument("--offline-routes", help="folder of route json files: record routes that were not executed")
    ap.add_argument("--only", default="", help="comma-separated task names")
    a = ap.parse_args()
    only = set(filter(None, a.only.split(",")))
    recs = []
    for rd in a.run_dirs:
        name = os.path.basename(os.path.normpath(rd))
        for t in sorted(os.listdir(rd)):
            td = os.path.join(rd, t)
            if os.path.isdir(td) and os.path.isfile(os.path.join(td, "result.json")) and (not only or t in only):
                recs.append(read_run(td, name))
    if a.offline_routes:
        for f in sorted(os.listdir(a.offline_routes)):
            route = json.load(open(os.path.join(a.offline_routes, f)))
            if route.get("primary") and (not only or route["task"] in only):
                recs.append({"id": f"route:{route['task']}", "task": route["task"], "run": "offline-route", "version": AGENT_VERSION,
                             "passed": None, "reward": None, "tests": None, "route": route, "route_status": None,
                             "calls": None, "cells": [],
                             "solver": [], "kind": "route-only"})
    write(recs, reset=a.reset)
    print(f"{len(recs)} records written to {RUNS_STORE}")
    for r in recs:
        print(f"  {r['id']}: package={route_state(r)} cells={len(r['cells'])} "
              f"call_log={'yes' if r['calls'] is not None else 'no'} passed={r['passed']}")


if __name__ == "__main__":
    sys.exit(main())

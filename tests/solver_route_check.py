"""Solver-side check of the graph route (no model calls). Runs inside the agent image, because the solver imports
litellm / minisweagent:

  make solver-check     (docker run ... vqa-agent image, v20110 solver at /opt/solve.py, v20110 qfref at /opt/qfref,
                         this repo at /repo, the QF-Bench tasks at /tasks)

Checks that graph_route_package() is all-or-nothing: on any problem the card selection is returned unchanged.
"""
import copy
import importlib.util
import json
import os
import pathlib
import sys
import tempfile

spec = importlib.util.spec_from_file_location("solver", "/opt/solve.py")
S = importlib.util.module_from_spec(spec)
sys.argv = ["solve.py"]
spec.loader.exec_module(S)

TMP = pathlib.Path(tempfile.mkdtemp())
ROUTE = json.load(open("/repo/eval/router/routes/evt-pot-var.json"))
ROOT = pathlib.Path(S.QFREF_ROOT, "qfref", "entries")
INDEX = json.loads((ROOT / "index.json").read_text())
S.GRAPH_ROUTE = str(TMP / "graph_route.json")
S.GRAPH_ROUTE_STATUS = str(TMP / "status.json")
S.TASK_STATEMENT = "/tasks/evt-pot-var/instruction.md"
BASE = ["var_es_return_series", "arch_conventions"]   # a keyword selection that does not include the package cards
fails = []


def run(route, index=INDEX, names=BASE):
    if route is None:
        if os.path.exists(S.GRAPH_ROUTE):
            os.remove(S.GRAPH_ROUTE)
    else:
        pathlib.Path(S.GRAPH_ROUTE).write_text(json.dumps(route))
    text, out = S.graph_route_package(ROOT, index, list(names))
    st = json.loads(pathlib.Path(S.GRAPH_ROUTE_STATUS).read_text()) if os.path.exists(S.GRAPH_ROUTE_STATUS) else None
    if os.path.exists(S.GRAPH_ROUTE_STATUS):
        os.remove(S.GRAPH_ROUTE_STATUS)
    return text, out, st


def expect(name, cond):
    print(("ok   " if cond else "FAIL ") + name)
    if not cond:
        fails.append(name)


def rejected(name, route, **kw):
    text, out, st = run(route, **kw)
    expect(name, text == "" and out == kw.get("names", BASE) and st and st["accepted"] is False)


text, out, st = run(None)
expect("no route file: nothing changes, no status written", text == "" and out == BASE and st is None)

r = copy.deepcopy(ROUTE)
r["primary"] = None
rejected("route without a package: nothing changes", r)

text, out, st = run(ROUTE)
expect("valid route: accepted, package first, its cards added",
       text == ROUTE["packages_text"] and st["accepted"] and set(ROUTE["entries"]) <= set(out) and out[:2] == BASE)

r = copy.deepcopy(ROUTE)
k = next(k for k in r["manifest"] if k.endswith("garch11.py"))
r["manifest"][k] = "0" * 16
rejected("a changed qfref module: rejected, selection unchanged", r)

r = copy.deepcopy(ROUTE)
r["manifest"]["qfref/entries/graph_packages.json"] = "0" * 16
rejected("changed method packages: rejected", r)

r = copy.deepcopy(ROUTE)
r["manifest"]["qfref/not_there.py"] = "0" * 16
rejected("a missing file: rejected", r)

r = copy.deepcopy(ROUTE)
r["task_statement_sha16"] = "0" * 16
rejected("route made for another task: rejected", r)

r = copy.deepcopy(ROUTE)
r["packages_text"] += " (edited)"
rejected("package text edited after routing: rejected", r)

r = copy.deepcopy(ROUTE)
r["manifest"] = {}
rejected("route without a manifest: rejected", r)

idx = copy.deepcopy(INDEX)
idx["arch_conventions"] = dict(idx["arch_conventions"], supersedes=idx["arch_conventions"].get("supersedes", []) + [ROUTE["entries"][1]])
rejected("a package method card superseded by an attached card: rejected", ROUTE, index=idx)

idx = copy.deepcopy(INDEX)
idx[ROUTE["primary"]] = dict(idx[ROUTE["primary"]], supersedes=["var_es_return_series"])
text, out, st = run(ROUTE, index=idx)
expect("a package card supersedes an attached card: the package only adds, the attached card stays",
       st["accepted"] and out[:2] == BASE and st["kept_although_superseded"] == ["var_es_return_series"])

# The real path: keyword selection + route, for every routed task of the offline check.
for f in sorted(os.listdir("/repo/eval/router/routes")):
    route = json.load(open(os.path.join("/repo/eval/router/routes", f)))
    if not route.get("primary"):
        continue
    S.TASK_STATEMENT = f"/tasks/{route['task']}/instruction.md"
    pathlib.Path(S.GRAPH_ROUTE).write_text(json.dumps(route))
    block = S.reference_block()
    st = json.loads(pathlib.Path(S.GRAPH_ROUTE_STATUS).read_text())
    S.GRAPH_ROUTE = str(TMP / "absent.json")
    plain = S.reference_block()
    S.GRAPH_ROUTE = str(TMP / "graph_route.json")
    body = block[len(route["packages_text"]):]
    # every card attached without the route is still attached with it (the package only adds)
    missing = [line for line in plain.split("\n# ")[1:] if ("\n# " + line) not in body]
    expect(f"reference_block on {route['task']}: package accepted, first, nothing removed",
           st["accepted"] and block.startswith(route["packages_text"]) and not missing)

print(f"{len(fails)} failed")
sys.exit(1 if fails else 0)

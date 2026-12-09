#!/usr/bin/env python3
"""Export the router store (LAMUIR_STORE, default store/router-v20114.db) and store/runs.db to docs/trace/data/graph.json for the in-browser viewer.

Everything is read back from the two Relate stores with Cypher (nothing is recomputed here). The
viewer loads this file into Relate WASM and draws only subgraphs it queries for one run.

  python3 -m lamuir_router.export_viz
"""
import json
import os

import relate

from . import ROOT, RUNS_STORE, STORE

OUT = os.path.join(ROOT, "docs", "trace", "data", "graph.json")
KNOWLEDGE = ("Method", "Concept", "APIRef", "Snippet", "Task")
EDGES = ("REQUIRES", "SUPERSEDES", "IMPLEMENTED_BY", "VALIDATED_BY", "REQUIRES_PARAMETER", "ON_FAIL", "CALLS")


def rows(cur, q, p=None):
    cur.execute(q, p or {})
    return cur.fetchall()


def main():
    k = relate.connect(STORE, read_only=True).cursor()
    nodes = []
    for lab in KNOWLEDGE:
        for r in rows(k, f"MATCH (n:{lab}) RETURN n.id AS id, n.kind AS kind, n.label AS label, n.layer AS layer, "
                         "n.title AS title, n.line AS line, n.content_hash AS hash, n.added_in AS added_in, "
                         "n.package_label AS package"):
            r["type"] = lab
            nodes.append(r)
    edges = []
    for t in EDGES:
        for r in rows(k, f"MATCH (a)-[e:{t}]->(b) RETURN a.id AS src, b.id AS dst, properties(e) AS p"):
            p = r.pop("p") or {}
            edges.append({"type": t, "src": r["src"], "dst": r["dst"],
                          "param": p.get("param"), "action": p.get("action"), "match": p.get("match"),
                          "when": p.get("when"), "call": p.get("call")})
    meta = rows(k, "MATCH (m:Meta) RETURN m.corpus_hash AS corpus_hash, m.qfref AS qfref, m.cards AS cards")[0]
    runs, run_edges = [], []
    if os.path.exists(RUNS_STORE):
        r_ = relate.connect(RUNS_STORE, read_only=True).cursor()
        for r in rows(r_, "MATCH (x:Run) RETURN properties(x) AS p"):
            runs.append(r["p"])
        for r in rows(r_, "MATCH (x:Run)-[e]->(n) RETURN x.id AS run, type(e) AS type, n.id AS node, properties(e) AS p"):
            run_edges.append({"run": r["run"], "type": r["type"], "node": r["node"], **(r["p"] or {})})
    meta["counts"] = {lab: sum(n["type"] == lab for n in nodes) for lab in KNOWLEDGE}
    meta["counts"]["edges"] = len(edges)
    meta["counts"]["runs"] = len(runs)
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    json.dump({"meta": meta, "nodes": nodes, "edges": edges, "runs": runs, "run_edges": run_edges},
              open(OUT, "w"), ensure_ascii=False)
    print(f"wrote {OUT}: {len(nodes)} nodes, {len(edges)} edges, {len(runs)} runs, {len(run_edges)} run edges, "
          f"{os.path.getsize(OUT) // 1024} KB")


if __name__ == "__main__":
    main()

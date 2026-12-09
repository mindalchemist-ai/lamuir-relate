#!/usr/bin/env python3
"""Build store/router.db: the Relate graph the router queries.

Single source: the qfref package the solver itself ships with (LAMUIR_QFREF, default
bench/versions/<version>/qfref). Card text in the graph is byte-for-byte the text the model
is shown, and every node carries a content hash, so a run can be tied to exactly what it saw.

Nodes (four knowledge kinds + Task; Run lives in runs.db):
  Method   kb cards (a procedure)                          layer 1
  Concept  convention cards (what must be decided)         layer 2
  APIRef   api / library_reference cards                   layer 2 (collapsed in views)
  Snippet  public functions of qfref modules               layer 3, kind 'compute' | 'check' (layer 4)
  Task     QF-Bench tasks listed in eval/router/tasks.txt  layer 0
  Term     trigger phrases (seeding only, never drawn)

Edges:
  REQUIRES        Method -> Concept/APIRef/Method   index.json requires[]; packages requires_methods {when}
  SUPERSEDES      newer -> older {scope}            index.json supersedes[]; scope 'when_both_match' (the
                                                    solver drops the older card only when the newer is attached)
  REPLACES        newer -> older                    index.json replaces[]; recorded only, the solver ignores it
  IMPLEMENTED_BY  Method -> Snippet(compute)        packages entry[]
  VALIDATED_BY    Method -> Snippet(check)          packages checks[]
  REQUIRES_PARAMETER Method -> Concept {param,...}  packages requires_parameter[]: a parameter the method needs;
                                                    the value is decided per task, not stored in the graph
  ON_FAIL         Snippet(check) -> card {match, action}
  CALLS           Snippet -> APIRef                 library calls found in the function source
  TAGGED          Method -> Term                    packages triggers[] (the router's seeds)

Run: python3 -m lamuir_router.build
"""
import ast
import hashlib
import json
import os
import re
import shutil
import sys

import relate

from . import AGENT_VERSION, LAYER, QFREF, STORE, qfbench_tasks

# The few cards whose stored type does not say what they are (checked by hand; see docs/router.md).
# Rule first: an id containing "convention" is a Concept. Then these hand-checked exceptions.
RECLASS = {
    "provided_script_convention_audit": ("Method", "an audit procedure, not a convention"),
    "arch_conventions": ("Concept", "also holds fitting steps and check code"),
    "var_es_return_series": ("Concept", "loss sign, quantile rules, windows: conventions, stored as kb"),
    "estimator_variants": ("Concept", "ddof, recursion seeds, rounding: conventions, stored as kb"),
}
TYPE_KIND = {"kb": "Method", "conventions": "Concept", "api": "APIRef", "libref": "APIRef"}


def sha(text):
    return hashlib.sha256(text.encode("utf-8") if isinstance(text, str) else text).hexdigest()[:16]


def short_label(text, n=3):
    words = re.sub(r"[`*_#]", "", text).split()
    return " ".join(words[:n])


def load_cards(qfref=QFREF):
    entries = os.path.join(qfref, "qfref", "entries")
    index = json.load(open(os.path.join(entries, "index.json"), encoding="utf-8"))
    rag = json.load(open(os.path.join(qfref, "rag_index_v1.json"), encoding="utf-8"))
    base_type = {}
    for atom in rag.get("atoms", []):
        base_type.setdefault(atom.get("base"), atom.get("type"))
    cards = {}
    for name in sorted(os.listdir(entries)):
        if not name.endswith(".md"):
            continue
        cid = name[:-3]
        raw = open(os.path.join(entries, name), "rb").read()
        text = raw.decode("utf-8")
        t = base_type.get(cid) or ("api" if cid.startswith("api_") else "libref" if cid.startswith("library_reference")
                                   else "conventions" if "convention" in cid else "kb")
        kind = "Concept" if ("convention" in cid and t not in ("api", "libref")) else TYPE_KIND.get(t, "Method")
        kind, note = RECLASS.get(cid, (kind, ""))
        meta = index.get(cid, {})
        m = re.search(r"^#\s+(.+?)\s*$", text, re.M)
        title = m.group(1).strip() if m else cid
        cards[cid] = {"id": cid, "kind": kind, "type": t, "reclass_note": note, "title": title,
                      "line": meta.get("line", ""), "match": meta.get("match", []), "exclude": meta.get("exclude", []),
                      "requires": [r for r in meta.get("requires", []) if r != cid],
                      "supersedes": [r for r in meta.get("supersedes", []) if r != cid],
                      "replaces": [r for r in meta.get("replaces", []) if r != cid],
                      "doc": text, "hash": sha(raw), "label": short_label(meta.get("line") or title)}
    return cards, index


def load_packages(qfref=QFREF):
    p = os.path.join(qfref, "qfref", "entries", "graph_packages.json")
    raw = open(p, "rb").read()
    return json.loads(raw), sha(raw)


def load_snippets(modules, cards, qfref=QFREF):
    """Public functions of the named qfref modules, with their docstring and source hash."""
    api_ids = [c for c, v in cards.items() if v["kind"] == "APIRef" and c.startswith("api_core_")]
    # api_core_scipy_optimize_minimize -> "optimize.minimize"; api_core_arch_arch_model -> "arch_model"
    api_pat = {}
    for a in api_ids:
        parts = a[len("api_core_"):].split("_")
        if len(parts) >= 3:
            api_pat[a] = re.compile(r"\b" + re.escape(parts[-2] + "." + parts[-1]) + r"\(")
    api_pat["api_core_arch_arch_model"] = re.compile(r"\barch_model\(")
    out = {}
    for mod in sorted(modules):
        path = os.path.join(qfref, "qfref", mod + ".py")
        src = open(path, encoding="utf-8").read()
        tree = ast.parse(src)
        for node in tree.body:
            if isinstance(node, ast.FunctionDef) and not node.name.startswith("_"):
                fsrc = ast.get_source_segment(src, node) or ""
                sid = f"qfref.{mod}.{node.name}"
                doc = ast.get_docstring(node) or ""
                out[sid] = {"id": sid, "module": mod, "name": node.name, "doc": doc,
                            "kind": "check" if node.name.startswith("check") else "compute",
                            "hash": sha(fsrc), "label": node.name,
                            "calls": sorted(a for a, p in api_pat.items() if a in cards and p.search(fsrc))}
    return out


TASKS_FILE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "eval", "router", "tasks.txt")


def task_list(path=TASKS_FILE):
    """The 86 QF-Bench task names (eval/router/tasks.txt, in the repo; no local run folder needed)."""
    return [l.strip() for l in open(path) if l.strip() and not l.startswith("#")]


def manifest(qfref=QFREF):
    """sha256[:16] of every file of the qfref package (paths relative to the package root, as /opt/qfref in the
    container). The route carries it and the solver re-checks it, so a package is only used with the exact
    cards, index, method packages and Python modules it was routed from."""
    out = {}
    for d, subdirs, files in os.walk(qfref):
        subdirs[:] = sorted(x for x in subdirs if x != "__pycache__" and not x.startswith("."))
        for f in sorted(files):
            if f.endswith((".pyc", ".pyo")) or f.startswith("."):
                continue
            full = os.path.join(d, f)
            out[os.path.relpath(full, qfref).replace(os.sep, "/")] = sha(open(full, "rb").read())
    return out


def build(store=STORE, qfref=QFREF, verbose=True, task_hashes=True):
    """task_hashes=False builds without a QF-Bench checkout: Task nodes get an empty statement_hash (the graph then
    differs from one built with the tasks). With task_hashes=True, QFBENCH_TASKS must be set."""
    tasks_root = qfbench_tasks() if task_hashes else None
    cards, index = load_cards(qfref)
    pk, pk_hash = load_packages(qfref)
    packages = pk["packages"]
    mods = set()
    for p in packages:
        for e in p.get("entry", []) + p.get("checks", []):
            if e["snippet"].startswith("qfref."):
                mods.add(e["snippet"].split(".")[1])
    snippets = load_snippets(mods, cards, qfref)

    if os.path.exists(store):
        shutil.rmtree(store) if os.path.isdir(store) else os.remove(store)
    os.makedirs(os.path.dirname(store), exist_ok=True)
    con = relate.connect(store)
    cur = con.cursor()
    n = {}

    def bump(k):
        n[k] = n.get(k, 0) + 1

    files = manifest(qfref)
    corpus_hash = sha(json.dumps(files, sort_keys=True))   # every file of the package, not only the cards
    cur.execute("CREATE (:Meta {id:'meta', qfref:$q, corpus_hash:$h, packages_hash:$p, cards:$n, manifest:$mf})",
                {"q": qfref, "h": corpus_hash, "p": pk_hash, "n": len(cards), "mf": json.dumps(files, sort_keys=True)})

    pkg_by_method = {p["method"]: p for p in packages}
    for cid, c in cards.items():
        kind = c["kind"]
        p = pkg_by_method.get(cid)
        cur.execute(f"CREATE (:{kind} {{id:$id, kind:$k, type:$t, title:$title, line:$line, label:$label, layer:$layer, "
                    "added_in:'v20102', active:true, doc:$doc, content_hash:$h, exclude_terms:$ex, reclass_note:$rn, "
                    "package:$pkg, package_label:$pl, priority:$pr})",
                    {"id": cid, "k": kind, "t": c["type"], "title": c["title"], "line": c["line"],
                     "label": (p["label"] if p else c["label"]), "layer": LAYER[kind], "doc": c["doc"], "h": c["hash"],
                     "ex": json.dumps(c["exclude"]), "rn": c["reclass_note"],
                     "pkg": json.dumps(p) if p else None, "pl": p["label"] if p else None,
                     "pr": p.get("priority", 0) if p else 0})
        bump(kind)
    for sid, s in snippets.items():
        layer = LAYER["Check"] if s["kind"] == "check" else LAYER["Snippet"]
        cur.execute("CREATE (:Snippet {id:$id, kind:$k, module:$m, name:$name, label:$label, layer:$layer, "
                    "added_in:$v, active:true, doc:$doc, content_hash:$h})",
                    {"id": sid, "k": s["kind"], "m": s["module"], "name": s["name"], "label": s["label"],
                     "layer": layer, "v": AGENT_VERSION, "doc": s["doc"], "h": s["hash"]})
        bump("Snippet")

    def edge(a, b, rel, props=None):
        props = props or {}
        sets = ", ".join(f"{k}:${k}" for k in props)
        cur.execute(f"MATCH (x {{id:$a}}), (y {{id:$b}}) CREATE (x)-[:{rel} {{{sets}}}]->(y)", {"a": a, "b": b, **props})
        bump(rel)

    for cid, c in cards.items():
        for r in c["requires"]:
            if r in cards:
                edge(cid, r, "REQUIRES", {"source": "index.json", "when": "", "provides": "", "use_if": ""})
        for r in c["supersedes"]:   # the solver drops the older card when the newer one is attached
            if r in cards:
                edge(cid, r, "SUPERSEDES", {"scope": "when_both_match", "source": "index.json supersedes"})
        for r in c["replaces"]:     # recorded only: the solver does not act on "replaces"
            if r in cards:
                edge(cid, r, "REPLACES", {"source": "index.json replaces", "solver_effect": "none"})
    for sid, s in snippets.items():
        for a in s["calls"]:
            edge(sid, a, "CALLS")

    missing = []
    for p in packages:
        m = p["method"]
        if m not in cards:
            missing.append(m)
            continue
        for rm in p.get("requires_methods", []):
            edge(m, rm["method"], "REQUIRES", {"source": "graph_packages.json", "when": rm.get("when", ""),
                                               "provides": rm.get("provides", ""), "use_if": rm.get("use_if", "")})
        for d in p.get("requires_parameter", []):
            edge(m, d["concept"], "REQUIRES_PARAMETER", {"param": d["param"], "why": d["why"], "rules": json.dumps(d["rules"]),
                                                         "from_fields": json.dumps(d.get("from_fields", []))})
        for e in p.get("entry", []):
            if e["snippet"] in snippets:
                edge(m, e["snippet"], "IMPLEMENTED_BY", {"call": e["call"], "returns": e.get("returns", ""),
                                                         "when": e.get("when", ""), "condition": e.get("condition", ""),
                                                         "contract": e.get("contract", "")})
        for ch in p.get("checks", []):
            if ch["snippet"] not in snippets:
                missing.append(ch["snippet"])
                continue
            edge(m, ch["snippet"], "VALIDATED_BY", {"call": ch["call"], "when": ch.get("when", ""),
                                                    "condition": ch.get("condition", "")})
            for f in ch.get("on_fail", []):
                edge(ch["snippet"], f["target"], "ON_FAIL", {"match": f["match"], "action": f["action"],
                                                             "kind": f.get("kind", "diagnostic")})
        for t in p.get("triggers", []):
            cur.execute("MERGE (:Term {name:$t})", {"t": t})
            cur.execute("MATCH (x {id:$a}), (t:Term {name:$t}) CREATE (x)-[:TAGGED]->(t)", {"a": m, "t": t})
            bump("TAGGED")

    tasks = task_list()
    for t in tasks:
        f = os.path.join(tasks_root, t, "instruction.md") if tasks_root else ""
        h = sha(open(f, "rb").read()) if f and os.path.isfile(f) else ""
        cur.execute("CREATE (:Task {id:$id, label:$id, layer:0, statement_hash:$h})", {"id": "task:" + t, "h": h})
        bump("Task")
    con.commit() if hasattr(con, "commit") else None
    con.close()
    report = {"store": store, "corpus_hash": corpus_hash, "counts": n, "missing_refs": missing,
              "cards": len(cards), "snippets": len(snippets), "packages": len(packages)}
    if verbose:
        print(json.dumps(report, indent=1))
    return report


if __name__ == "__main__":
    # --no-task-hashes: build without a QF-Bench checkout (Task.statement_hash left empty)
    try:
        rep = build(task_hashes="--no-task-hashes" not in sys.argv[1:])
    except RuntimeError as exc:
        sys.exit(f"lamuir_router.build: {exc}\n(or pass --no-task-hashes to build without task statement hashes)")
    sys.exit(0 if not rep["missing_refs"] else 1)

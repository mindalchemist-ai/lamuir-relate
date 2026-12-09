#!/usr/bin/env python3
"""Did the model read a retired card? Reads finished runs only (no model calls, changes nothing).

A retired card (index.json 'merged_into') is no longer attached automatically, but the model can still reach it:
qfref.show(q) prints every entry whose name equals q or whose one-line description contains q, and qfref.catalog()
lists every entry. This is one of the conditions for deleting the retired files (the retired files stay on disk):
the run's trajectories must show that no task read one.

For every task of each run, from trace/mini.traj.json:
  - attached:  a retired card's title is in the first prompt (the solver attached it; should not happen for a run
               of the version that retired it; for an older run judged with --index it shows what that run saw);
  - read:      a qfref.show(...) call whose query hits a retired card (same rule as qfref.show), or the card's
               title in a cell's output, or its file name (<card>.md) in the code;
  - listed:    qfref.catalog() was called, so the retired cards were named (not read);
  - unresolved: qfref.show(<expression>) whose query is not a string literal (checked through the output only).
Exit status 1 if any task attached or read a retired card, 0 otherwise; the per-task report goes to stdout and,
with --json, to a file.

  python3 eval/cards/trace_check.py <run dir> [...]
  python3 eval/cards/trace_check.py --index <v20111 index.json> <older run>   # what v20111 would have exposed
"""
import argparse
import json
import os
import re
import sys

VERSIONS = os.environ.get("LAMUIR_VERSIONS", os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "bench", "versions"))
SHOW_LIT = re.compile(r"\b(?:qfref\s*\.\s*)?show\s*\(\s*(?:name\s*=\s*)?(['\"])(.*?)\1")
SHOW_EXPR = re.compile(r"\bqfref\s*\.\s*show\s*\(\s*(?!['\"]|name\s*=\s*['\"])([^)\n]*)")
CATALOG = re.compile(r"\bqfref\s*\.\s*catalog\s*\(\s*\)")


def run_version(run_dir):
    s = os.path.join(run_dir, "summary.md")
    m = re.search(r"verified-quant-agent (v\d+)", open(s).read()) if os.path.isfile(s) else None
    return m.group(1) if m else None


def load_index(path):
    idx = json.load(open(path))
    entries = os.path.dirname(path)
    retired = {n: e["merged_into"] for n, e in idx.items() if e.get("merged_into")}
    titles = {}
    for n in retired:
        f = os.path.join(entries, f"{n}.md")
        if os.path.isfile(f):
            first = next((ln.strip() for ln in open(f) if ln.startswith("# ")), "")
            titles[n] = first
    lines = {n: e.get("line", "") for n, e in idx.items()}
    return lines, retired, titles


def show_hits(query, lines):
    q = query.strip().lower()
    return [n for n, line in lines.items() if q == n or q in line.lower()]


def cells(traj):
    msgs = json.load(open(traj)).get("messages", [])
    prompt = "\n".join(str(m.get("content") or "") for m in msgs if m.get("role") in ("system", "user"))
    out, pending = [], {}
    for m in msgs:
        for tc in m.get("tool_calls") or []:
            try:
                code = json.loads(tc["function"]["arguments"]).get("code", "")
            except (ValueError, KeyError, TypeError):
                code = ""
            pending[tc.get("id")] = len(out)
            out.append({"code": code, "output": ""})
        if m.get("role") == "tool":
            j = pending.get(m.get("tool_call_id"), len(out) - 1)
            if 0 <= j < len(out):
                o = m.get("content") or ""
                try:
                    o = json.loads(o).get("output", o)
                except (ValueError, AttributeError):
                    pass
                out[j]["output"] += str(o)
    return prompt, out


def check_task(task_dir, lines, retired, titles):
    traj = os.path.join(task_dir, "trace", "mini.traj.json")
    if not os.path.isfile(traj):
        return None
    prompt, cs = cells(traj)
    rec = {"task": os.path.basename(task_dir), "attached": [], "read": [], "listed": False, "unresolved": [],
           "show_calls": []}
    rec["attached"] = [n for n, t in titles.items() if t and t in prompt]
    for i, c in enumerate(cs, 1):
        if CATALOG.search(c["code"]):
            rec["listed"] = True
        for m in SHOW_EXPR.finditer(c["code"]):
            rec["show_calls"].append({"cell": i, "query": m.group(1).strip()})
            rec["unresolved"].append({"cell": i, "arg": m.group(1).strip()})
        for m in SHOW_LIT.finditer(c["code"]):
            if not m.group(0).lstrip().startswith("qfref") and "qfref" not in c["code"]:
                continue   # show('...') in a cell that never touches qfref: not the qfref helper
            q = m.group(2)
            rec["show_calls"].append({"cell": i, "query": q})
            for n in show_hits(q, lines):
                if n in retired:
                    rec["read"].append({"cell": i, "card": n, "how": f"qfref.show({q!r})"})
        for n, t in titles.items():
            if t and t in c["output"] and not any(r["cell"] == i and r["card"] == n for r in rec["read"]):
                rec["read"].append({"cell": i, "card": n, "how": "title in the cell output"})
            if f"{n}.md" in c["code"]:
                rec["read"].append({"cell": i, "card": n, "how": f"{n}.md in the code"})
    return rec


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("runs", nargs="+")
    ap.add_argument("--index", help="index.json to judge against (default: the run's own agent version)")
    ap.add_argument("--json", help="write the per-task report here")
    a = ap.parse_args()
    report, bad = [], 0
    for run in a.runs:
        path = a.index or os.path.join(VERSIONS, run_version(run) or "?", "qfref", "qfref", "entries", "index.json")
        if not os.path.isfile(path):
            print(f"{run}: no index.json for its agent version ({path}); pass --index")
            bad += 1
            continue
        lines, retired, titles = load_index(path)
        own = run_version(run) == path.split("/versions/")[-1].split("/")[0] if "/versions/" in path else True
        print(f"== {os.path.basename(os.path.normpath(run))}  (judged against {path}; retired: {sorted(retired) or 'none'})")
        for t in sorted(os.listdir(run)):
            rec = check_task(os.path.join(run, t), lines, retired, titles)
            if rec is None:
                continue
            rec["run"] = os.path.basename(os.path.normpath(run))
            report.append(rec)
            rec["own_version"] = own
            # judged against another version's index: an attached card was attached by that run's own version,
            # which still matched it; reported (it shows what the model saw), not counted
            flag = (("ATTACHED" if own else "had-it") if rec["attached"] else "READ" if rec["read"]
                    else "listed" if rec["listed"] else "")
            if flag or rec["show_calls"] or rec["unresolved"]:
                print(f"  {flag or 'ok':8} {t}: show calls {[s['query'] for s in rec['show_calls']]}"
                      + "".join(f"\n           read {r['card']} (cell {r['cell']}, {r['how']})" for r in rec["read"])
                      + "".join(f"\n           unresolved show({u['arg']}) in cell {u['cell']}" for u in rec["unresolved"])
                      + (f"\n           attached in the prompt: {rec['attached']}" if rec["attached"] else ""))
            bad += bool((rec["attached"] and own) or rec["read"])
    n = len(report)
    print(f"{n} task trajectories: {sum(bool(r['attached']) for r in report)} attached a retired card, "
          f"{sum(bool(r['read']) for r in report)} read one, {sum(r['listed'] for r in report)} listed the catalog, "
          f"{sum(bool(r['unresolved']) for r in report)} with unresolved show() queries")
    if a.json:
        json.dump(report, open(a.json, "w"), indent=1)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())

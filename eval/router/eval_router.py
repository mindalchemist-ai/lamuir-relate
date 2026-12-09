#!/usr/bin/env python3
"""Offline routing check over the 86 tasks (no model calls). Exit status 1 on any mismatch.

For every task: run the router and compare with eval/router/gold.json
  - the candidate packages (or no package): the same set, and the same first candidate;
  - for every parameter of the routed tasks: the status (filled / evidence / no evidence); a value only where it comes
    from a declared parameter-file field, with the expected conversion (e.g. alpha = 1 - backtest_level);
  - the expected key phrases are quoted ('must_quote');
  - source accuracy: every quoted sentence is found verbatim (whitespace aside) in the file it names, so a quote never
    drops a negation or condition that sits inside it;
  - no value from wording reaches a call: a parameter that is not filled keeps its <param> in the call template;
  - the package text stays within budget.
Writes eval/router/results.json and the routes to eval/router/routes/<task>.json.

What this does NOT check: generalisation to new wording (the labels and rules come from the same developer and the same
86 tasks: this is consistency on the development set), or whether a package helps the model.

  python3 eval/router/eval_router.py
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))
from lamuir_router import qfbench_tasks  # noqa: E402
from lamuir_router.build import task_list  # noqa: E402
from lamuir_router.route import BUDGET_CHARS, route, task_sources  # noqa: E402


def norm(t):
    return " ".join(t.split())


def param_errors(r, want, sources):
    texts = {src: norm(t) for src, t in sources}
    got = {f"{m}.{d['param']}": d for m, ds in r["decisions"].items() for d in ds}
    errs = []
    for k in sorted(set(got) | set(want)):
        if k not in got or k not in want:
            errs.append(f"{k}: {'missing' if k not in got else 'unexpected'}")
            continue
        g, w = got[k], want[k]
        if g["status"] != w["status"]:
            errs.append(f"{k}: want {w['status']}, got {g['status']}")
        if g["status"] == "filled" and (g["value"] != w.get("value") or not g.get("source", {}).get("key")):
            errs.append(f"{k}: filled {g['value']!r} from {g.get('source')}, want {w.get('value')!r} from a parameter field")
        quotes = norm(" | ".join(ev["sentence"] for ev in g["evidence"])).lower()
        for phrase in w.get("must_quote", []):
            if norm(phrase).lower() not in quotes:
                errs.append(f"{k}: expected a quote containing {phrase!r}")
        for ev in g["evidence"]:
            pieces = [p for p in ev["sentence"].split("…") if p.strip()]
            if not all(norm(p) in texts.get(ev["file"], "") for p in pieces):
                errs.append(f"{k}: quote not verbatim in {ev['file']}: {ev['sentence'][:80]!r}")
    for m, part in (r.get("parts") or {}).items():
        tmpl = " ".join(x["call"] for x in part["entry"] + part["checks"])
        for d in r["decisions"][m]:
            ph = f"<{d['param']}>"
            if ph in tmpl and d["status"] != "filled" and ph not in r["packages_text"]:
                errs.append(f"{m}.{d['param']}: not filled from a field, but its {ph} is gone from the calls")
            if d["status"] == "filled" and ph in r["packages_text"]:
                errs.append(f"{m}.{d['param']}: filled but {ph} left in the package text")
    return errs


def main():
    gold = json.load(open(os.path.join(HERE, "gold.json")))
    os.makedirs(os.path.join(HERE, "routes"), exist_ok=True)
    rows = []
    tasks_root = qfbench_tasks()   # clear error when QFBENCH_TASKS is unset
    for t in task_list():
        td = os.path.join(tasks_root, t)
        r = route(td)
        json.dump(r, open(os.path.join(HERE, "routes", t + ".json"), "w"), indent=1, ensure_ascii=False)
        want = gold["candidates"].get(t, [])
        got = r["chosen"]
        errs = param_errors(r, gold["parameters"].get(t, {}), task_sources(td)) if want else []
        statuses = [d["status"] for ds in r["decisions"].values() for d in ds]
        rows.append({"task": t, "want": want, "got": got, "ok": set(want) == set(got) and want[:1] == got[:1],
                     "linked": r["sub_methods"],
                     "errors": errs, "chars": r.get("packages_chars", 0),
                     "within_budget": r.get("packages_chars", 0) <= BUDGET_CHARS,
                     "quotes": sum(len(d["evidence"]) for ds in r["decisions"].values() for d in ds),
                     **{s: statuses.count(s) for s in ("filled", "evidence", "no evidence")}})
    pos = [x for x in rows if x["want"]]
    neg = [x for x in rows if not x["want"]]
    bad = [x for x in rows if not (x["ok"] and not x["errors"] and x["within_budget"])]
    summary = {"tasks": len(rows), "correct_candidates": sum(x["ok"] for x in rows),
               "should_route": len(pos), "routed_correctly": sum(x["ok"] for x in pos),
               "should_not_route": len(neg), "false_packages": sum(not x["ok"] for x in neg),
               "parameters_checked": sum(len(gold["parameters"].get(x["task"], {})) for x in pos),
               "quotes": sum(x["quotes"] for x in rows), "errors": sum(len(x["errors"]) for x in rows),
               "over_budget": sum(not x["within_budget"] for x in rows),
               "parameters": {k: sum(x[k] for x in rows) for k in ("filled", "evidence", "no evidence")},
               "failed_tasks": [x["task"] for x in bad]}
    json.dump({"summary": summary, "rows": rows}, open(os.path.join(HERE, "results.json"), "w"), indent=1)
    print(json.dumps(summary, indent=1))
    for x in rows:
        if x in bad or x["want"]:
            print(("BAD " if x in bad else "OK  ") + f"{x['task']}: want {x['want']} got {x['got']} linked {x['linked']} "
                  f"{x['chars']} chars" + "".join(f"\n      {e}" for e in x["errors"]))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())

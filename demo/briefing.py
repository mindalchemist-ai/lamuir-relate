"""Replay the graph briefing of one benchmark task on the committed Relate store (no key, no Docker, no server)."""
import argparse, json, os, sys, time
import relate

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ap = argparse.ArgumentParser(description=__doc__)
ap.add_argument("--task", default="evt-pot-var", help="a task with a recorded route in eval/router/routes/")
ap.add_argument("--store", default=os.path.join(ROOT, "store", "router-v20114.db"))
ap.add_argument("--full", action="store_true", help="print the whole briefing, not the first 40 lines")
a = ap.parse_args()

rec = json.load(open(os.path.join(ROOT, "eval", "router", "routes", a.task + ".json")))
cur = relate.connect(a.store, read_only=True).cursor()
print(f"Task: {a.task}")
print(f"Phrases found in the task ({len(rec['hits'])}): {', '.join(rec['hits'])}\n")
total, same = 0.0, True
for i, q in enumerate(rec["cypher"], 1):
    t = time.perf_counter()
    cur.execute(q["cypher"], q.get("params") or {})
    n = len(cur.fetchall())
    ms = (time.perf_counter() - t) * 1e3
    total += ms
    same &= n == q["rows"]
    print(f"{i:>2}. {q['purpose'][:58]:<58} {n:>3} rows {ms:6.2f} ms  " + ("ok" if n == q["rows"] else f"DIFFERS from record: {q['rows']}"))
print(f"\n{len(rec['cypher'])} Cypher queries, {total:.0f} ms in total, "
      + ("every row count matches the recorded run." if same else "ROW COUNTS DIFFER."))
print("Methods chosen: " + (", ".join(rec["chosen"]) or "none (this task runs without a graph briefing)"))
print("----- the briefing the agent receives -----")
lines = rec["packages_text"].splitlines()
print("\n".join(lines if a.full else lines[:40]))
if not a.full and len(lines) > 40:
    print(f"... ({len(lines) - 40} more lines; --full prints all {len(rec['packages_text'])} characters)")
sys.exit(0 if same else 1)

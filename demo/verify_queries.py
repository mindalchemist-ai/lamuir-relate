"""Re-run the Cypher shown in the demo against the real Relate store and print rows and timings.

    pip install relate-db==1.2.0
    python3 demo/verify_queries.py store/router-v20114.db

Every count on the close-up board (3 methods, 2 linked methods, 9 parameters, 4 functions, 2 checks, 5 fallbacks)
and the terminal on the evidence board (2 rows from the word "Kupiec") comes from these queries.
"""
import sys, time
import relate

con = relate.connect(sys.argv[1] if len(sys.argv) > 1 else "store/router-v20114.db", read_only=True)
cur = con.cursor()

def q(label, cypher, params=None):
    ts = []
    for _ in range(7):
        t = time.perf_counter(); cur.execute(cypher, params or {}); rows = cur.fetchall(); ts.append((time.perf_counter() - t) * 1e3)
    print(f"{label:<28} {len(rows):>2} rows   median {sorted(ts)[3]:.2f} ms")
    return [dict(r) for r in rows]

print("nodes", q("count nodes", "MATCH (n) RETURN count(n) AS n")[0]["n"],
      "relationships", q("count relationships", "MATCH ()-[r]->() RETURN count(r) AS n")[0]["n"])
hits = ["GARCH", "GPD", "GARCH-EVT", "Kupiec", "conditional coverage"]
methods = q("TAGGED", "MATCH (m:Method)-[:TAGGED]->(t:Term) WHERE t.name IN $hits AND m.package IS NOT NULL "
            "RETURN m.id AS id, collect(t.name) AS why", {"hits": hits})
q("REQUIRES*1..2", "MATCH (m:Method {id:$id})-[rs:REQUIRES*1..2]->(s:Method) WHERE s.package IS NOT NULL RETURN s.id AS id",
  {"id": "method_evt_pot_tail_risk"})
tot = dict(params=0, functions=0, checks=0, fallbacks=0)
for m in methods:
    tot["params"] += len(q("REQUIRES_PARAMETER", "MATCH (m {id:$id})-[d:REQUIRES_PARAMETER]->(c) RETURN d.param AS p", {"id": m["id"]}))
    tot["functions"] += len(q("IMPLEMENTED_BY", "MATCH (m {id:$id})-[e:IMPLEMENTED_BY]->(s:Snippet) RETURN s.id AS id", {"id": m["id"]}))
    checks = q("VALIDATED_BY", "MATCH (m {id:$id})-[v:VALIDATED_BY]->(k:Snippet) RETURN k.id AS id", {"id": m["id"]})
    tot["checks"] += len(checks)
    for k in checks:
        tot["fallbacks"] += len(q("ON_FAIL", "MATCH (k {id:$id})-[f:ON_FAIL]->(t) RETURN f.action AS a", {"id": k["id"]}))
print(tot)
for r in q("two hops from 'Kupiec'", "MATCH (t:Term {name:'Kupiec'})<-[:TAGGED]-(m:Method)-[d:REQUIRES_PARAMETER]->(c:Concept) "
           "RETURN d.param AS param, d.why AS why"):
    print("  ", r["param"], "|", r["why"])

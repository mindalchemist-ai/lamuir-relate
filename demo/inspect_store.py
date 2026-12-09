"""Count what is in the committed Relate store and walk one real path through it (read-only)."""
import os, sys
import relate

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
store = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "store", "router-v20114.db")
cur = relate.connect(store, read_only=True).cursor()


def q(cypher, params=None):
    cur.execute(cypher, params or {})
    return [dict(r) for r in cur.fetchall()]


n = q("MATCH (n) RETURN count(n) AS n")[0]["n"]
r = q("MATCH ()-[r]->() RETURN count(r) AS n")[0]["n"]
print(f"{store}\n{n} nodes, {r} relationships\n")
print("Nodes by label")
for row in q("MATCH (n) RETURN labels(n)[0] AS label, count(n) AS c ORDER BY c DESC"):
    print(f"  {row['label']:<20} {row['c']:>4}")
print("Relationships by type")
for row in q("MATCH ()-[r]->() RETURN type(r) AS type, count(r) AS c ORDER BY c DESC"):
    print(f"  {row['type']:<20} {row['c']:>4}")
wired = q("MATCH (m:Method)-[]-() WITH DISTINCT m RETURN count(m) AS c")[0]["c"]
heads = q("MATCH (m:Method) WHERE m.package IS NOT NULL RETURN count(m) AS c")[0]["c"]
print(f"Methods with at least one relationship: {wired}; heading a method package: {heads}\n")

print("One path: the word 'Kupiec' in a task -> the method it calls for -> the decisions that method needs first")
for row in q("MATCH (t:Term {name: 'Kupiec'})<-[:TAGGED]-(m:Method)-[d:REQUIRES_PARAMETER]->(c:Concept) "
             "RETURN m.label AS method, d.param AS decision, c.label AS concept, d.why AS why ORDER BY decision"):
    print(f"  (Term 'Kupiec')<-[:TAGGED]-({row['method']})-[:REQUIRES_PARAMETER {{param: '{row['decision']}'}}]->({row['concept']})")
    print(f"      why: {row['why']}")

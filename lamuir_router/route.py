#!/usr/bin/env python3
"""Route one task to a method package by querying store/router.db (run on the host, before solving).

Steps (every graph step is a Cypher query, logged with its parameters and row count):
  1. read the task: instruction.md plus the small text files the agent will also see (data/*.md, *.json, *.txt)
  2. seed: trigger phrases found in the text -> Methods that carry a package (exclude terms honoured)
  3. every method whose phrases appear (not negated) is a candidate, up to 3, ordered by priority (none excluded)
  4. expand by purpose, not by distance:
       REQUIRES*1..2 -> sub-methods with a package, kept only if the edge's `when` matches the task
       REQUIRES_PARAMETER -> parameters the method needs; sentences of the task that may bear on each are quoted
                             (a value is filled only from a declared parameter-file field, never from wording)
       IMPLEMENTED_BY / VALIDATED_BY / ON_FAIL -> callable entry points, checks, and what to do on failure
  5. assemble a compact package text under a budget, plus route.json for the run record

Usage:
  python3 -m lamuir_router.route --task-dir <QF-Bench task> [--out route.json] [--print]
"""
import argparse
import hashlib
import json
import os
import re
import sys

import relate

from . import ROUTER_VERSION, STORE

BUDGET_CHARS = 8000          # target for the method packages only (~2k tokens), not a hard cap; the reference block is extra
TEXT_FILE_LIMIT = 20000      # small text inputs only; the agent reads the same files
HEADER = ("Candidate method packages from Lamuir's knowledge graph (Relate), found from phrases in the task. They are "
          "references, not a plan: use a package only if the task actually requires that method; the task may need "
          "several of them, parts of them, or a method not listed here. Where the task text differs, follow the task text.")
MAX_CANDIDATES = 3
# A trigger is set aside only when a ban is aimed at the method itself, right before the phrase: "do not fit GARCH",
# "without a GARCH model", "instead of GARCH". "Do not demean returns before fitting GARCH" bans a preprocessing step,
# not the method, so GARCH stays a candidate. When the scope is unclear the candidate stays and the model decides.
BAN_BEFORE = re.compile(
    r"(?:\b(?:do|does|should|must|need|may|can)\s*(?:not|n't)|\bdon't|\bnever|\bnot|\bno|\bwithout|\binstead of|"
    r"\brather than|\bavoid|\bexcept)\s+"
    r"(?:(?:use|using|fit|fitting|apply|applying|estimate|estimating|run|running|employ|employing|rely on|relying on|"
    r"model|modelling|modeling)\s+)?(?:(?:an?|the|any)\s+)?$", re.I)


def sha16(b):
    return hashlib.sha256(b).hexdigest()[:16]


def stale_files(qfref, files):
    bad = []
    for rel, h in files.items():
        f = os.path.join(qfref, rel)
        if not os.path.isfile(f):
            bad.append(rel)
            continue
        with open(f, "rb") as fh:
            if sha16(fh.read()) != h:
                bad.append(rel)
    if not files:
        bad.append("(no manifest in store)")
    return bad


def match_text(text):
    """Same normalisation as the solver's trigger matching."""
    return " " + re.sub(r"[^a-z0-9]+", " ", text.lower()).strip() + " "


def phrase_rx(phrase):
    """A trigger as a phrase in the raw text: word-bounded, case-insensitive, punctuation kept
    ("10-K" must not match "N = 10, K = 3", which the solver's letters-only normalisation allows)."""
    body = re.escape(phrase).replace(r"\ ", r"\s+").replace(r"\-", "[-\u2010-\u2013]")   # a hyphen, never a space: "10 k values" is not "10-K"
    return re.compile(r"(?<![A-Za-z0-9])" + body + r"(?![A-Za-z0-9])", re.I)


def task_sources(task_dir):
    out = []
    p = os.path.join(task_dir, "instruction.md")
    out.append(("instruction.md", open(p, encoding="utf-8", errors="replace").read()))
    data = os.path.join(task_dir, "environment", "data")
    if os.path.isdir(data):
        for name in sorted(os.listdir(data)):
            f = os.path.join(data, name)
            if os.path.isfile(f) and name.lower().endswith((".md", ".txt", ".json")) and os.path.getsize(f) <= TEXT_FILE_LIMIT:
                out.append(("data/" + name, open(f, encoding="utf-8", errors="replace").read()))
    return out


class Q:
    """Runs Cypher on the store and keeps a log of every query for the run record."""

    def __init__(self, store):
        self.con = relate.connect(store, read_only=True)
        self.cur = self.con.cursor()
        self.log = []

    def __call__(self, purpose, query, params=None):
        self.cur.execute(query, params or {})
        rows = self.cur.fetchall()
        self.log.append({"purpose": purpose, "cypher": " ".join(query.split()), "params": params or {}, "rows": len(rows)})
        return rows


SENT_END = re.compile(r"[.!?](?=\s)|\n\s*\n|\n\s*[-*#|>]")
SENTENCE_MAX = 320           # a longer sentence is quoted as a window around the match, marked with "…"
EVIDENCE_MAX = 3             # sentences quoted per parameter
TRANSFORMS = {"x": lambda x: x, "1 - x": lambda x: round(1 - x, 10)}


def sentence_at(text, a, b):
    """Bounds of the sentence (or list item) holding text[a:b]. A '.' inside a number or a name is not an end."""
    start = 0
    for m in SENT_END.finditer(text, 0, a):
        start = m.end()
    m = SENT_END.search(text, b)
    return start, (m.start() + 1 if m else len(text))


def sentence_quote(text, a, b):
    """The whole sentence, verbatim except for whitespace; a window of it (from at most 160 characters before the
    match, so a negation or condition in front is kept) if the sentence is very long."""
    s0, s1 = sentence_at(text, a, b)
    while s0 < a and text[s0] in " \t\n-#>|":   # list markers only; Markdown emphasis (**) is kept
        s0 += 1
    if s1 - s0 > SENTENCE_MAX:
        lo, hi = max(s0, a - 160), min(s1, b + 160)
        return ("…" if lo > s0 else "") + " ".join(text[lo:hi].split()) + ("…" if hi < s1 else "")
    return " ".join(text[s0:s1].split())


def field_values(sources, specs):
    """Values of declared task-parameter fields (any depth of the JSON inputs), converted as declared."""
    out = []

    def walk(o, src):
        if isinstance(o, dict):
            for k, v in o.items():
                for spec in specs:
                    if k == spec["key"] and isinstance(v, (int, float)) and not isinstance(v, bool):
                        if spec["transform"] == "1 - x" and not 0.5 < v < 1:
                            continue   # not a confidence level after all: do not convert
                        out.append({"value": TRANSFORMS[spec["transform"]](v), "file": src, "key": k, "raw": v,
                                    "derivation": f"{spec['meaning']}: {k} = {v}"
                                                  + (f", so 1 - {v} = {TRANSFORMS['1 - x'](v)}" if spec["transform"] == "1 - x" else "")})
                walk(v, src)
        elif isinstance(o, list):
            for v in o:
                walk(v, src)

    for src, text in sources:
        if src.endswith(".json"):
            try:
                walk(json.loads(text), src)
            except ValueError:
                pass
    return out


def gather(param, rules, sources, from_fields=()):
    """What the router can offer the model about one required parameter. It never decides a value from wording:
    filled          the value comes from a declared task-parameter field with a declared conversion (one value only)
    evidence        sentences of the task that may bear on it, quoted in full as candidate evidence
    no evidence     the router found nothing; the task may still settle it
    A sentence is quoted only if it matches a rule phrase and the rule's 'context'. JSON inputs are read by field only."""
    fields = field_values(sources, from_fields)
    per_rule, seen = [], set()
    for r in rules:
        evidence = []
        per_rule.append(evidence)
        rx = re.compile(r["re"], re.I)
        ctx = re.compile(r["context"], re.I) if r.get("context") else None
        for src, text in sources:
            if src.endswith(".json"):
                continue
            for m in rx.finditer(text):
                s0, s1 = sentence_at(text, m.start(), m.end())
                if ctx and not ctx.search(text[s0:s1]):
                    continue
                if (src, s0) in seen:
                    continue
                seen.add((src, s0))
                evidence.append({"file": src, "scope": r.get("scope", ""), "sentence": sentence_quote(text, m.start(), m.end()),
                                 "match": m.group(0), "hint": r.get("hint")})
    # take the rules in turn (each rule's first sentence before any second one), so every scope gets quoted
    evidence = [lst[i] for i in range(max(map(len, per_rule), default=0)) for lst in per_rule if i < len(lst)][:EVIDENCE_MAX]
    values = {json.dumps(f["value"]) for f in fields}
    if len(values) == 1:
        f = fields[0]
        return {"param": param, "status": "filled", "value": f["value"], "source": {"file": f["file"], "key": f["key"], "raw": f["raw"]},
                "derivation": f["derivation"], "evidence": evidence}
    return {"param": param, "status": "evidence" if evidence or fields else "no evidence", "value": None,
            "fields": [{"file": f["file"], "key": f["key"], "raw": f["raw"]} for f in fields], "evidence": evidence}


def method_parts(q, mid, sources):
    decide = q("REQUIRES_PARAMETER: parameters the method needs", "MATCH (m {id:$id})-[d:REQUIRES_PARAMETER]->(c) "
               "RETURN d.param AS param, d.why AS why, d.rules AS rules, d.from_fields AS from_fields, c.id AS concept", {"id": mid})
    entry = q("IMPLEMENTED_BY: callable code", "MATCH (m {id:$id})-[e:IMPLEMENTED_BY]->(s:Snippet) "
              "RETURN s.id AS id, s.content_hash AS h, e.call AS call, e.returns AS returns, e.when AS w, e.condition AS cond, e.contract AS contract", {"id": mid})
    checks = q("VALIDATED_BY: checks", "MATCH (m {id:$id})-[v:VALIDATED_BY]->(k:Snippet) "
               "RETURN k.id AS id, k.content_hash AS h, v.call AS call, v.when AS w, v.condition AS cond", {"id": mid})
    for k in checks:
        k["on_fail"] = q("ON_FAIL: next step when a check fails", "MATCH (k {id:$id})-[f:ON_FAIL]->(t) "
                         "RETURN f.match AS match, f.action AS action, f.kind AS kind, t.id AS target", {"id": k["id"]})
    alltext = "\n".join(t for _, t in sources)
    keep = lambda w: not w or re.search(w, alltext, re.I)
    decisions = []
    for d in decide:
        r = gather(d["param"], json.loads(d["rules"]), sources, json.loads(d.get("from_fields") or "[]"))
        r.update({"concept": d["concept"], "why": d["why"]})
        decisions.append(r)
    return {"decisions": decisions, "entry": [e for e in entry if keep(e["w"])], "checks": [k for k in checks if keep(k["w"])]}


def lit(v):
    return json.dumps(v) if isinstance(v, str) else repr(v)


def fill(call, decisions):
    """Put values from declared parameter fields into a call template; everything else stays <param> for the model."""
    for d in decisions:
        if d["status"] == "filled":
            call = call.replace(f"<{d['param']}>", lit(d["value"]))
    return call


def render(order, chosen, why, links, parts, pkgs, detail=2, summary=(), bans=None):
    """detail only changes how many quotes are shown (2: all, 1: one per scope, 0: none). Applicability, input contracts,
    failure hints and limits are never trimmed. Candidates beyond the full-package limit are listed in 'summary' with
    their purpose and entry points: summary only, not judged inapplicable."""
    bans = bans or {}
    lines = [HEADER, ""]
    num = {mid: i for i, mid in enumerate(order, 1)}
    for mid in order:
        p, pt = pkgs[mid], parts[mid]
        if mid in chosen:
            lines.append(f"[{num[mid]}] {p['label']} - card `{mid}` - candidate (the task mentions: {', '.join(why[mid][:3])})")
        else:
            lines.append(f"[{num[mid]}] {p['label']} - card `{mid}` - linked from another candidate")
        for ln in links.get(mid, []):
            lines.append(f"Linked from [{num[ln['from']]}]: provides {ln['provides']}; needed only if {ln['use_if']}.")
        for b in bans.get(mid, []):
            lines.append(f"The task says: \"{b}\" It is listed only through the link above; follow the task.")
        lines.append(f"When it applies: {p['applies_when']}")
        if pt["decisions"]:
            lines.append("Parameters this method requires. Decide each from the whole task and its inputs; quoted sentences "
                         "are candidate evidence the router found, not decisions and not the full requirement:")
            for d in pt["decisions"]:
                if d["status"] == "filled":
                    lines.append(f"  - {d['param']} = {lit(d['value'])}  (from {d['source']['file']}: {d['derivation']})")
                else:
                    lines.append(f"  - {d['param']}: {d['why']}" + ("" if d["evidence"] or d.get("fields") else
                                                                      "  (the router found no sentence about it)"))
                # detail 2: every quote; 1 and 0: one quote per scope (so both scopes of a two-stage task stay)
                shown = (d["evidence"] if detail >= 2 else
                         list({ev["scope"]: ev for ev in reversed(d["evidence"])}.values())[::-1] if detail == 1 else [])
                if len(shown) < len(d["evidence"]):
                    lines.append(f"      ({len(d['evidence']) - len(shown)} more sentence(s) found, not shown for length)")
                for ev in shown:
                    lines.append(f"      {ev['file']}{' [' + ev['scope'] + ']' if ev['scope'] else ''}: \"{ev['sentence']}\"")
                for f in d.get("fields", []):
                    lines.append(f"      {f['file']}: {f['key']} = {f['raw']}")
        conds = {x.get("cond") or "" for x in pt["entry"] + pt["checks"]}
        if len(conds) == 1 and "" not in conds:     # the condition goes right above the calls it limits
            lines.append(f"The calls and check below apply {conds.pop()}.")
            conds = set()
        for e in pt["entry"]:
            cond = f" [{e['cond']}]" if e.get("cond") and conds else ""
            lines.append(f"Call{cond}: {fill(e['call'], pt['decisions'])}" + (f"  -> {e['returns']}" if e["returns"] else ""))
            if e.get("contract"):
                lines.append(f"  inputs: {e['contract']}")
        for k in pt["checks"]:
            cond = f" [{k['cond']}]" if k.get("cond") and conds else ""
            lines.append(f"Check{cond}: {fill(k['call'], pt['decisions'])}")
            for f in k["on_fail"]:
                kind = "must fix" if f.get("kind") == "contract" else "diagnostic"
                what = f"\"{f['match'].split('|')[0]}\"" if f["match"] != "." else "a problem"
                lines.append(f"  if it reports {what} ({kind}): {f['action']}")
        if p.get("limits"):
            lines.append(f"Limits: {p['limits']}")
        lines.append("")
    if summary:
        lines.append("Also candidates, shown as a summary only for length (not judged inapplicable; qfref.show(card) "
                     "prints the full card):")
        for mid in summary:
            p, pt = pkgs[mid], parts[mid]
            calls = sorted({e["id"].split(".")[-1] for e in pt["entry"] + pt["checks"]})
            lines.append(f"  - {p['label']} - card `{mid}` (the task mentions: {', '.join(why.get(mid, [])[:3])}). "
                         f"When it applies: {p['applies_when']}" + (f" Functions: {', '.join(calls)}." if calls else ""))
    return "\n".join(lines).rstrip()


def route(task_dir, store=STORE):
    sources = task_sources(task_dir)
    raw = "\n".join(t for _, t in sources)
    text = match_text(raw)
    q = Q(store)
    meta = q("store identity", "MATCH (m:Meta) RETURN m.corpus_hash AS h, m.qfref AS qfref, m.manifest AS mf")[0]
    files = json.loads(meta["mf"] or "{}")
    stale = stale_files(meta["qfref"], files)
    if stale:   # the store was built from other files than the package the solver will see
        raise SystemExit(f"[router] store/router.db is out of date with {meta['qfref']}: {stale[:5]} "
                         "(rebuild with: python3 -m lamuir_router.build)")
    terms = [r["t"] for r in q("all trigger phrases", "MATCH (t:Term) RETURN t.name AS t")]
    hits = sorted(t for t in terms if live_hits(t, raw))
    negated = sorted(t for t in terms if t not in hits and phrase_rx(t).search(raw))
    banned = {t: ban_sentences(t, raw) for t in terms if ban_sentences(t, raw)}
    cands = q("seed: methods with a package tagged by the phrases found",
              "MATCH (m:Method)-[:TAGGED]->(t:Term) WHERE t.name IN $hits AND m.package IS NOT NULL "
              "RETURN m.id AS id, m.priority AS pr, m.exclude_terms AS ex, collect(t.name) AS why", {"hits": hits})
    cands = [c for c in cands if not any(match_text(x) in text for x in json.loads(c["ex"] or "[]"))]
    cands.sort(key=lambda c: (-c["pr"], c["id"]))   # priority orders the candidates; it does not exclude any
    result = {"router_version": ROUTER_VERSION, "task": os.path.basename(os.path.normpath(task_dir)),
              "corpus_hash": meta["h"], "qfref": meta["qfref"], "sources": [s for s, _ in sources],
              "hits": hits, "negated_hits": negated, "banned": banned,
              "candidates": [{"id": c["id"], "priority": c["pr"], "why": sorted(c["why"])} for c in cands],
              "primary": None, "chosen": [], "sub_methods": [], "links": {}, "also_matched": [], "decisions": {},
              "summarised": [], "packages_text": "", "entries": [], "hashes": {}, "retrieved": [], "cypher": None,
              "task_statement_sha16": sha16(open(os.path.join(task_dir, "instruction.md"), "rb").read())}
    if not cands:
        result["cypher"] = q.log
        return result
    alltext = "\n".join(t for _, t in sources)
    why = {c["id"]: sorted(c["why"]) for c in cands}
    ids = [c["id"] for c in cands]
    links, subs = {}, []
    for c in ids:
        rows = q("REQUIRES*1..2: methods that may supply an input",
                 "MATCH (m:Method {id:$id})-[rs:REQUIRES*1..2]->(s:Method) WHERE s.package IS NOT NULL "
                 "RETURN s.id AS id, [r IN rs | r.when] AS whens, [r IN rs | r.provides] AS provides, "
                 "[r IN rs | r.use_if] AS use_if", {"id": c})
        for r in rows:
            if r["id"] == c or not all((not w) or re.search(w, alltext, re.I) for w in r["whens"]):
                continue
            ln = {"from": c, "provides": r["provides"][-1] or "an input", "use_if": r["use_if"][-1] or "the task needs it"}
            if ln not in links.setdefault(r["id"], []):
                links[r["id"]].append(ln)
            if r["id"] not in ids and r["id"] not in subs:
                subs.append(r["id"])
    pk_rows = q("package and card hash of the methods",
                "MATCH (m:Method) WHERE m.id IN $ids RETURN m.id AS id, m.package AS pkg, m.content_hash AS h",
                {"ids": ids + subs})
    pkgs = {r["id"]: json.loads(r["pkg"]) for r in pk_rows}
    hashes = {r["id"]: r["h"] for r in pk_rows}
    subs.sort(key=lambda x: -pkgs[x].get("priority", 0))
    parts = {mid: method_parts(q, mid, sources) for mid in ids + subs}
    tag_rows = q("trigger phrases of the methods (to show a ban next to a method that comes back through a link)",
                 "MATCH (m:Method)-[:TAGGED]->(t:Term) WHERE m.id IN $ids AND t.name IN $b RETURN m.id AS id, collect(t.name) AS ts",
                 {"ids": ids + subs, "b": list(banned)})
    bans_of = {r["id"]: list(dict.fromkeys(s for t in r["ts"] for s in banned[t])) for r in tag_rows}
    # Up to MAX_CANDIDATES candidates get a full package; the rest are summarised (name, purpose, functions), and a
    # summarised candidate that a full one links to is shown in full as linked, so a dependency is never cut off.
    chosen, text_out = ids[:MAX_CANDIDATES], ""
    while True:
        rest = [c for c in ids if c not in chosen]
        keep_subs = [x for x in rest + subs if any(ln["from"] in chosen for ln in links.get(x, []))]
        order = chosen + keep_subs
        lk = {m: [ln for ln in links.get(m, []) if ln["from"] in chosen] for m in order}
        omitted = [c for c in rest if c not in keep_subs]
        bans = {m: bans_of.get(m, []) for m in keep_subs}
        for detail in (2, 1, 0):
            text_out = render(order, chosen, why, lk, parts, pkgs, detail, omitted, bans)
            if len(text_out) <= BUDGET_CHARS:
                break
        if len(text_out) <= BUDGET_CHARS or len(chosen) == 1:
            break
        chosen = chosen[:-1]   # still too long: fewer full packages; the others are summarised
    retrieved = list(order)
    for mid in order:
        pt = parts[mid]
        retrieved += [d["concept"] for d in pt["decisions"]] + [e["id"] for e in pt["entry"]] + [k["id"] for k in pt["checks"]]
        retrieved += [f["target"] for k in pt["checks"] for f in k["on_fail"]]
        for e in pt["entry"] + pt["checks"]:
            hashes[e["id"]] = e["h"]
    result.update({"primary": chosen[0], "chosen": chosen, "sub_methods": keep_subs, "links": lk,
                   "also_matched": omitted, "summarised": omitted, "banned": banned,
                   "decisions": {mid: parts[mid]["decisions"] for mid in order},
                   "parts": {mid: {"entry": [{"id": e["id"], "call": e["call"]} for e in parts[mid]["entry"]],
                                   "checks": [{"id": k["id"], "call": k["call"], "on_fail": k["on_fail"]} for k in parts[mid]["checks"]]}
                             for mid in order},
                   "packages_text": text_out, "packages_chars": len(text_out),
                   "entries": order, "hashes": {k: v for k, v in hashes.items() if k in retrieved},
                   "retrieved": list(dict.fromkeys(retrieved)), "cypher": q.log})
    result["route_hash"] = sha16(text_out.encode())   # the solver recomputes it from packages_text
    result["manifest"] = files                        # the solver re-checks every file before using the package
    return result


def live_hits(term, raw):
    """Occurrences of a trigger phrase that are not the object of a ban aimed at the method ("Do not fit GARCH")."""
    return [m for m in phrase_rx(term).finditer(raw) if not banned_at(raw, m)]


def banned_at(raw, m):
    s0, _ = sentence_at(raw, m.start(), m.end())
    return bool(BAN_BEFORE.search(raw[max(s0, m.start() - 60):m.start()]))


def ban_sentences(term, raw):
    out = []
    for m in phrase_rx(term).finditer(raw):
        if banned_at(raw, m):
            s0, s1 = sentence_at(raw, m.start(), m.end())
            out.append(" ".join(raw[s0:s1].split()))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--task-dir", required=True)
    ap.add_argument("--out")
    ap.add_argument("--store", default=STORE)
    ap.add_argument("--print", action="store_true")
    a = ap.parse_args()
    r = route(a.task_dir, a.store)
    if a.out:
        os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
        json.dump(r, open(a.out, "w"), indent=1, ensure_ascii=False)
    if a.print or not a.out:
        print(r["packages_text"] or f"(no package: hits={r['hits']})")
    return 0


if __name__ == "__main__":
    sys.exit(main())

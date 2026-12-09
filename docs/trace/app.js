// Trace viewer: loads the router graph and the run records into Relate WASM, then draws, for one run,
// only the subgraph that Cypher returns. Steps are shown only when the run has the record behind them.
import init, { RelateDb } from '../relate-explorer/vendor/relate/relate.js';

const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? '').replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
const SVGNS = 'http://www.w3.org/2000/svg';
const COLOR = { Task: 'var(--task)', Method: 'var(--method)', Concept: 'var(--concept)', APIRef: 'var(--api)', Snippet: 'var(--snippet)' };
const COLS = ['Task', 'Method', 'Concept / API', 'Function', 'Check'];
const queries = [];   // every Cypher this page ran, for the "Under the hood" panel
let db, data, current = null, stepIdx = 0, timer = null;

function q(label, cypher, params) {
  const res = JSON.parse(db.execute(cypher, params ? JSON.stringify(params) : null));
  if (res.error) throw new Error(`${label}: ${res.error}`);
  const rows = res.rows ?? res.data ?? res;
  queries.push({ label, cypher, params, n: Array.isArray(rows) ? rows.length : 0 });
  return rows;
}

// ------------------------------------------------------------------ load
function load() {
  const byType = {};
  for (const n of data.nodes) (byType[n.type] ??= []).push(n);
  for (const [t, rows] of Object.entries(byType)) {
    q(`load ${t}`, `UNWIND $rows AS r CREATE (:${t} {id: r.id, kind: r.kind, label: r.label, layer: r.layer, title: r.title, line: r.line, hash: r.hash, package: r.package})`, { rows });
  }
  const eByType = {};
  for (const e of data.edges) (eByType[e.type] ??= []).push(e);
  for (const [t, rows] of Object.entries(eByType)) {
    q(`load ${t}`, `UNWIND $rows AS e MATCH (a {id: e.src}), (b {id: e.dst}) CREATE (a)-[:${t} {param: e.param, action: e.action, match: e.match, call: e.call}]->(b)`, { rows });
  }
  q('load runs', `UNWIND $rows AS r CREATE (:Run {id: r.id, task: r.task, run: r.run, version: r.version, passed: r.passed, tests: r.tests, kind: r.kind,
    routed: r.routed, primary: r.primary, has_call_log: r.has_call_log, has_trajectory: r.has_trajectory, decisions: r.decisions,
    cypher: r.cypher, cells: r.cells, solver: r.solver, packages_text: r.packages_text, route_hash: r.route_hash, corpus_hash: r.corpus_hash,
    route_state: r.route_state, route_problems: r.route_problems, chosen: r.chosen})`, { rows: data.runs });
  const rByType = {};
  for (const e of data.run_edges) (rByType[e.type] ??= []).push({ run: e.run, node: e.node, p: JSON.stringify(e) });
  for (const [t, rows] of Object.entries(rByType)) {
    q(`load ${t}`, `UNWIND $rows AS e MATCH (x:Run {id: e.run}), (n {id: e.node}) CREATE (x)-[:${t} {p: e.p}]->(n)`, { rows });
  }
}

// ------------------------------------------------------------------ queries for one run
const Q_TRACE = `MATCH (r:Run {id: $run})-[e]->(n)
RETURN type(e) AS rel, n.id AS id, labels(n)[0] AS type, n.kind AS kind, n.label AS label, n.layer AS layer, e.p AS p`;
const Q_STRUCT = `MATCH (a)-[e]->(b)
WHERE a.id IN $ids AND b.id IN $ids AND type(e) IN ['REQUIRES','IMPLEMENTED_BY','VALIDATED_BY','REQUIRES_PARAMETER','ON_FAIL','SUPERSEDES']
RETURN a.id AS src, b.id AS dst, type(e) AS rel, e.param AS param, e.action AS action, e.match AS match`;
const Q_NODES = `MATCH (n) WHERE n.id IN $ids
RETURN n.id AS id, labels(n)[0] AS type, n.kind AS kind, n.label AS label, n.layer AS layer, n.line AS line, n.title AS title`;
const Q_API = `MATCH (s:Snippet)-[:CALLS]->(a:APIRef) WHERE s.id IN $ids
RETURN s.id AS src, a.id AS dst, a.label AS label`;

function trace(runId) {
  const run = q('the run', 'MATCH (r:Run {id: $run}) RETURN properties(r) AS r', { run: runId })[0].r;
  const ev = q('evidence edges of the run', Q_TRACE, { run: runId }).map(r => ({ ...r, p: r.p ? JSON.parse(r.p) : {} }));
  const by = (rel) => ev.filter(e => e.rel === rel);
  const taskId = by('OF_TASK')[0]?.id ?? `task:${run.task}`;
  const ids = new Set([taskId, ...ev.map(e => e.id)]);
  let nodes = q('nodes on the trace', Q_NODES, { ids: [...ids] });
  let edges = q('knowledge edges among them', Q_STRUCT, { ids: [...ids] });
  if ($('api').checked) {
    const extra = q('API cards the functions call', Q_API, { ids: [...ids] });
    const add = [...new Set(extra.map(e => e.dst))].filter(x => !ids.has(x));
    add.forEach(x => ids.add(x));
    if (add.length) nodes = nodes.concat(q('API nodes', Q_NODES, { ids: add }));
    edges = edges.concat(extra.map(e => ({ ...e, rel: 'CALLS' })));
  }
  const decisions = JSON.parse(run.decisions || '{}');
  const cells = JSON.parse(run.cells || '[]');
  return { run, ev, by, taskId, nodes, edges, decisions, cells, cypher: JSON.parse(run.cypher || '[]'), solver: JSON.parse(run.solver || '[]') };
}

// ------------------------------------------------------------------ steps (each needs its own record)
function steps(t) {
  const ids = (rel) => new Set(t.by(rel).map(e => e.id));
  const retrieved = ids('RETRIEVED'), prepared = ids('PREPARED'), injected = ids('INJECTED'), referenced = ids('REFERENCED'), executed = ids('EXECUTED'), checked = ids('CHECKED');
  const methods = t.run.primary ? [t.run.primary, ...[...retrieved].filter(i => t.nodes.find(n => n.id === i && n.type === 'Method' && i !== t.run.primary))] : [];
  const S = [];
  S.push({ key: 'task', title: '1 Task', show: new Set([t.taskId]), ok: true,
    desc: `QF-Bench task ${t.run.task}. The router reads its statement and the small text files the agent will also see.` });
  S.push({ key: 'query', title: '2 Query', show: new Set([t.taskId, ...retrieved]), edges: ['REQUIRES', 'ROUTED'], ok: retrieved.size > 0,
    desc: retrieved.size ? `Phrases in the task (not negated) make candidates of ${JSON.parse(t.run.chosen || '[]').join(', ')}: several independent methods can apply, and none is a plan. REQUIRES*1..2 adds methods that may supply an input, each with the condition under which it is needed. Everything else in the graph stays out.`
      : 'This run was made without the router: no Relate query was recorded.' });
  S.push({ key: 'decide', title: '3 Decide', show: new Set([t.taskId, ...retrieved]), edges: ['REQUIRES', 'ROUTED', 'REQUIRES_PARAMETER'], ok: Object.keys(t.decisions).length > 0,
    desc: 'REQUIRES_PARAMETER edges list the parameters the method needs. The router does not decide them from the wording: it quotes the sentences of the task that may bear on each (candidate evidence), and fills a value only from a declared parameter-file field with its conversion. The model decides the rest from the whole task.' });
  const rs = t.run.route_state;
  S.push({ key: 'inject', title: '4 Inject', show: new Set([t.taskId, ...retrieved]), focus: injected.size ? injected : prepared, edges: ['REQUIRES', 'ROUTED', 'REQUIRES_PARAMETER', 'IMPLEMENTED_BY', 'VALIDATED_BY'], ok: injected.size > 0,
    desc: rs === 'accepted' ? 'The solver re-checked every file the route was made from, then put this package first in the model\'s first message.'
      : rs === 'rejected' ? 'The router prepared a package, but the solver did NOT use it (see the problems on the right). The model saw its usual reference only.'
      : rs === 'offline (not run)' ? 'Prepared on the host only. This route was never run: nothing was sent to a model.'
      : rs === 'no solver record' ? 'Prepared on the host, but this run has no solver record of using it, so nothing here claims the model saw it.'
      : 'No package for this run.' });
  S.push({ key: 'code', title: '5 Code', show: new Set([t.taskId, ...retrieved, ...referenced]), focus: referenced, edges: ['REQUIRES', 'ROUTED', 'IMPLEMENTED_BY', 'VALIDATED_BY'], ok: t.cells.length > 0,
    desc: referenced.size ? `The model's code mentions ${[...referenced].map(s => s.split('.').pop()).join(', ')} from qfref (a text match on the trajectory: not proof it ran).`
      : (t.cells.length ? 'The model\'s code does not mention any routed function.' : 'No trajectory recorded.') });
  S.push({ key: 'run', title: '6 Executed', show: new Set([t.taskId, ...retrieved, ...referenced, ...executed]), focus: executed, edges: ['REQUIRES', 'ROUTED', 'IMPLEMENTED_BY', 'VALIDATED_BY'], ok: !!t.run.has_call_log,
    desc: t.run.has_call_log ? `qfref's call log inside the sandbox, calls made directly by the model's code: ${[...executed].map(s => s.split('.').pop()).join(', ') || 'none of the routed functions'}. Calls one qfref function makes inside another are not logged.`
      : 'No call log for this run (the call log exists from v20110 on), so nothing here claims a function ran.' });
  S.push({ key: 'check', title: '7 Check', show: new Set([t.taskId, ...retrieved, ...referenced, ...executed]), focus: checked, edges: ['REQUIRES', 'ROUTED', 'IMPLEMENTED_BY', 'VALIDATED_BY', 'ON_FAIL'], ok: checked.size > 0,
    desc: checked.size ? 'Check functions the model called, call by call: clean, warnings, errors or an exception. ON_FAIL edges light up only for a reported problem that matches them; they are suggested next steps, not evidence the model took them. A clean check is not a correct answer: see step 8.'
      : 'No direct check call recorded for this run (checks run inside other qfref functions are not logged).' });
  S.push({ key: 'grade', title: '8 Grade', show: new Set([t.taskId, ...retrieved, ...referenced, ...executed]), edges: ['REQUIRES', 'ROUTED', 'IMPLEMENTED_BY', 'VALIDATED_BY'], ok: t.run.passed !== null && t.run.passed !== undefined,
    desc: t.run.passed === null || t.run.passed === undefined ? (t.run.kind === 'route-only' ? 'Not run yet: this is a route computed offline, with no model call.' : 'No grade recorded for this run.')
      : `QF-Bench's own grader: ${t.run.passed ? 'PASS' : 'FAIL'} (${t.run.tests} tests).` });
  return S;
}

// ------------------------------------------------------------------ drawing
function column(n) {
  if (n.type === 'Task') return 0;
  if (n.type === 'Method') return 1;
  if (n.type === 'Concept' || n.type === 'APIRef') return 2;
  if (n.type === 'Snippet') return n.kind === 'check' ? 4 : 3;
  return 2;
}

function shape(n, w, h) {
  const c = COLOR[n.type] ?? '#999';
  if (n.type === 'Concept') return `<ellipse rx="${w / 2}" ry="${h / 2}" cx="${w / 2}" cy="${h / 2}" fill="#fff" stroke="${c}" stroke-width="2"/>`;
  if (n.type === 'Snippet' && n.kind === 'check') return `<polygon points="${w / 2},0 ${w},${h / 2} ${w / 2},${h} 0,${h / 2}" fill="#fff" stroke="${c}" stroke-width="2"/>`;
  if (n.type === 'Snippet') { const k = 10; return `<polygon points="${k},0 ${w - k},0 ${w},${h / 2} ${w - k},${h} ${k},${h} 0,${h / 2}" fill="#fff" stroke="${c}" stroke-width="2"/>`; }
  if (n.type === 'Task') return `<rect width="${w}" height="${h}" rx="3" fill="${c}"/>`;
  if (n.type === 'APIRef') return `<rect width="${w}" height="${h}" rx="2" fill="#f4f4f5" stroke="${c}"/>`;
  return `<rect width="${w}" height="${h}" rx="10" fill="#fff" stroke="${c}" stroke-width="2"/>`;
}

// An ON_FAIL edge applies only when a check call reported a problem whose message matches the edge's pattern.
function failMatches(chk, pattern) {
  if (!chk || !pattern) return false;
  let rx;
  try { rx = new RegExp(pattern, 'i'); } catch { return false; }
  return JSON.parse(chk.history || '[]').some(c => c.status !== 'clean' && c.status !== 'warnings' && c.msg && rx.test(c.msg));
}

function draw(t, step) {
  const svg = $('svg');
  const colW = 188, x0 = 14, nodeW = 156, nodeH = 40, gap = 18, top = 40;
  const cols = [[], [], [], [], []];
  const nodes = t.nodes.slice().sort((a, b) => (a.id === t.run.primary ? -1 : b.id === t.run.primary ? 1 : a.id.localeCompare(b.id)));
  nodes.forEach(n => cols[column(n)].push(n));
  const pos = {};
  cols.forEach((c, i) => c.forEach((n, j) => { pos[n.id] = { x: x0 + i * colW, y: top + j * (nodeH + gap) }; }));
  const height = Math.max(420, top + Math.max(...cols.map(c => c.length)) * (nodeH + gap) + 40);
  svg.setAttribute('width', x0 + 5 * colW);
  svg.setAttribute('height', height);
  const visible = (id) => step.show.has(id);
  const edges = [];
  const md = {};
  for (const e of t.edges) {
    if (e.rel !== 'REQUIRES_PARAMETER') { edges.push(e); continue; }
    const k = e.src + '>' + e.dst;
    if (md[k]) md[k].param += ', ' + e.param; else { md[k] = { ...e }; edges.push(md[k]); }
  }
  for (const c of JSON.parse(t.run.chosen || '[]')) edges.push({ src: t.taskId, dst: c, rel: 'ROUTED' });
  const evMap = Object.fromEntries(t.by('CHECKED').map(e => [e.id, e.p]));
  let out = COLS.map((c, i) => `<text class="colhead" x="${x0 + i * colW}" y="22">${c}</text>`).join('');
  for (const e of edges) {
    const a = pos[e.src], b = pos[e.dst];
    if (!a || !b) continue;
    const on = visible(e.src) && visible(e.dst) && (step.edges ?? []).includes(e.rel) && (e.rel !== 'ON_FAIL' || failMatches(evMap[e.src], e.match));
    const x1 = a.x + nodeW, y1 = a.y + nodeH / 2, x2 = b.x, y2 = b.y + nodeH / 2;
    const back = x2 <= x1;
    const d = back ? `M${a.x + nodeW / 2},${a.y + nodeH} C${a.x + nodeW / 2},${a.y + nodeH + 60} ${b.x + nodeW / 2},${b.y + nodeH + 60} ${b.x + nodeW / 2},${b.y + nodeH}`
      : `M${x1},${y1} C${x1 + 40},${y1} ${x2 - 40},${y2} ${x2},${y2}`;
    out += `<path class="edge ${e.rel}${on ? '' : ' dim'}" d="${d}" marker-end="url(#arr)"><title>${e.rel}${e.param ? ' ' + e.param : ''}${e.action ? ': ' + esc(e.action) : ''}</title></path>`;
    if (on && e.rel === 'REQUIRES_PARAMETER' && e.param) out += `<text class="elabel" x="${(x1 + x2) / 2 - 20}" y="${(y1 + y2) / 2 - 4}">${esc(e.param)}</text>`;
  }
  for (const n of nodes) {
    const p = pos[n.id];
    const dim = !visible(n.id) || (step.focus && step.focus.size && !step.focus.has(n.id) && n.type !== 'Task' && n.id !== t.run.primary);
    const chk = evMap[n.id];
    const badge = chk ? `<circle cx="${nodeW - 6}" cy="6" r="6" class="${chk.last_status === 'clean' ? 'status-good' : chk.last_status === 'warnings' ? 'status-warn' : 'status-bad'}"><title>last check: ${esc(chk.last_status)}</title></circle>` : '';
    const label = esc((n.label || n.id).slice(0, 22));
    const sub = esc(n.type === 'Snippet' ? n.id.split('.').slice(1, 2)[0] : n.type === 'Task' ? '' : n.id.slice(0, 26));
    out += `<g class="node${dim ? ' dim' : ''}" data-id="${esc(n.id)}" transform="translate(${p.x},${p.y})">${shape(n, nodeW, nodeH)}
      <text x="${nodeW / 2}" y="${sub ? 17 : 24}" text-anchor="middle" fill="${n.type === 'Task' ? '#fff' : 'var(--ink)'}">${label}</text>
      ${sub ? `<text class="sub" x="${nodeW / 2}" y="31" text-anchor="middle">${sub}</text>` : ''}${badge}<title>${esc(n.id)}\n${esc(n.line || n.title || '')}</title></g>`;
  }
  svg.innerHTML = `<defs><marker id="arr" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="#9a968d"/></marker></defs>` + out;
  svg.querySelectorAll('.node').forEach(g => g.addEventListener('click', () => sideNode(t, g.dataset.id)));
}

// ------------------------------------------------------------------ side panel
function sideStep(t, step) {
  const s = $('side');
  let h = '';
  if (step.key === 'task' || step.key === 'query') {
    h += `<h3>Run</h3><div>${esc(t.run.id)}</div><div class="ev">version ${esc(t.run.version)} · corpus ${esc(t.run.corpus_hash || '-')} · route ${esc(t.run.route_hash || '-')}</div>`;
    if (t.run.corpus_hash && t.run.corpus_hash !== data.meta.corpus_hash) h += `<p class="norec">This run was routed with graph ${esc(t.run.corpus_hash)}; the knowledge structure drawn is the current graph ${esc(data.meta.corpus_hash)}, which may differ.</p>`;
    h += `<h3>Records in this run</h3><div>${t.run.routed ? 'route (Relate queries)' : '<span class="norec">no route</span>'} · ${t.run.has_trajectory ? 'trajectory' : '<span class="norec">no trajectory</span>'} · ${t.run.has_call_log ? 'call log' : '<span class="norec">no call log</span>'} · ${t.run.passed === null || t.run.passed === undefined ? '<span class="norec">not graded</span>' : 'grade'}</div>`;
    if (t.cypher.length) h += `<h3>Router queries (${t.cypher.length})</h3>` + t.cypher.map(c => `<div class="ev">${esc(c.purpose)} → ${c.rows} rows</div>`).join('');
  }
  if (step.key === 'decide' || step.key === 'inject') {
    for (const [m, ds] of Object.entries(t.decisions)) {
      h += `<h3>${esc(m)}</h3>`;
      for (const d of ds) {
        const cls = d.status === 'filled' ? 'stated' : d.status === 'evidence' ? 'conflict' : 'notstated';
        const label = d.status === 'filled' ? 'from parameter file' : d.status === 'evidence' ? 'quoted, model decides' : 'no sentence found';
        h += `<div class="dec"><span class="chip ${cls}">${label}</span><b>${esc(d.param)}</b>${d.status === 'filled' ? ' = ' + esc(JSON.stringify(d.value)) : ''}
          ${d.status === 'filled' ? `<div class="ev">${esc(d.source.file)}: ${esc(d.derivation)}</div>` : ''}
          ${(d.evidence || []).map(ev => `<div class="ev">${esc(ev.file)}${ev.scope ? ' [' + esc(ev.scope) + ']' : ''}: “${esc(ev.sentence)}”</div>`).join('')}
          ${(d.fields || []).map(f => `<div class="ev">${esc(f.file)}: ${esc(f.key)} = ${esc(String(f.raw))}</div>`).join('')}</div>`;
      }
    }
    if (!Object.keys(t.decisions).length) h += '<p class="norec">No decisions recorded (no route).</p>';
  }
  if (step.key === 'inject' && t.run.packages_text) {
    const rs = t.run.route_state, probs = JSON.parse(t.run.route_problems || '[]');
    h += `<h3>Package state</h3><div><span class="chip ${rs === 'accepted' ? 'pass' : rs === 'rejected' ? 'fail' : 'notstated'}">${esc(rs)}</span></div>`;
    if (probs.length) h += `<div class="ev">solver: ${esc(probs.join('; '))}</div>`;
    h += `<h3>${rs === 'accepted' ? 'Package text the model received' : 'Package text prepared by the router (not shown to a model)'}</h3><pre>${esc(t.run.packages_text)}</pre>`;
  }
  if (step.key === 'code' || step.key === 'run') {
    const refs = Object.fromEntries(t.by('REFERENCED').map(e => [e.id, JSON.parse(e.p.cells || '[]')]));
    const names = Object.keys(refs).map(s => s.split('.').pop());
    const refCells = new Set(Object.values(refs).flat());
    if (!t.cells.length) h += '<p class="norec">No trajectory recorded.</p>';
    for (const c of t.cells) {
      if (refCells.size && !refCells.has(c.i)) continue;
      let code = esc(c.code.slice(0, 1800));
      for (const n of names) code = code.replace(new RegExp(`\\b${n}\\b`, 'g'), `<mark>${n}</mark>`);
      h += `<div class="cell ref"><div class="hd">cell ${c.i} · ${c.ok === false ? 'error' : 'ok'}</div><pre>${code}</pre><pre>${esc(c.output.slice(0, 600))}</pre></div>`;
    }
    if (refCells.size) h += `<p class="ev">Showing the ${refCells.size} cells that reference a routed function, out of ${t.cells.length}.</p>`;
  }
  if (step.key === 'check') {
    for (const e of t.by('CHECKED')) {
      const hist = JSON.parse(e.p.history || '[]');
      const chip = (c) => `<span class="chip ${c.status === 'clean' ? 'pass' : c.status === 'warnings' ? 'conflict' : 'fail'}" title="${esc(c.msg || c.exc || '')}">${c.status === 'exception' ? 'raised ' + esc(c.exc || '') : c.status === 'errors' ? c.errors + ' errors' : c.status === 'warnings' ? c.warnings + ' warnings' : 'clean'}</span>`;
      h += `<h3>${esc(e.id.split('.').pop())}</h3><div>each call: ${hist.map(chip).join(' → ')}</div><div class="ev">last call: ${esc(e.p.last_status)}</div>${e.p.msg ? `<div class="ev">${esc(e.p.msg)}</div>` : ''}`;
    }
    if (!t.by('CHECKED').length) h += '<p class="norec">No direct check call recorded. Checks that run inside other qfref functions (for example inside rolling_garch11_forecasts) are not logged.</p>';
  }
  if (step.key === 'grade') {
    h += t.run.passed === null || t.run.passed === undefined ? '<p class="norec">Not run yet. Offline route only.</p>'
      : `<p><span class="chip ${t.run.passed ? 'pass' : 'fail'}">${t.run.passed ? 'PASS' : 'FAIL'}</span> QF-Bench grader, ${esc(t.run.tests)} tests.</p>`;
    h += '<p class="ev">The grader result is the only claim about correctness on this page. Checks above are local consistency checks.</p>';
    if (t.solver.length) h += `<h3>Solver log</h3><pre>${esc(t.solver.join('\n'))}</pre>`;
  }
  s.innerHTML = h || '<p class="norec">Nothing recorded for this step.</p>';
}

function sideNode(t, id) {
  const n = t.nodes.find(x => x.id === id);
  if (!n) return;
  const out = q('edges of the clicked node', `MATCH (a {id: $id})-[e]->(b) WHERE type(e) <> 'TAGGED' RETURN type(e) AS rel, b.id AS id, e.param AS param, e.action AS action, e.call AS call`, { id });
  $('side').innerHTML = `<h3>${esc(n.type)}${n.kind ? ' · ' + esc(n.kind) : ''}</h3><div><b>${esc(n.id)}</b></div><div class="ev">${esc(n.line || n.title || '')}</div>
    <h3>Outgoing edges</h3>${out.map(e => `<div class="ev">${e.rel} → ${esc(e.id)}${e.param ? ' (' + esc(e.param) + ')' : ''}${e.call ? ': ' + esc(e.call) : ''}${e.action ? ': ' + esc(e.action) : ''}</div>`).join('') || '<p class="norec">none</p>'}`;
}

// ------------------------------------------------------------------ coverage
function coverage() {
  const rows = q('coverage', `MATCH (r:Run)-[e]->(n)
WHERE type(e) IN ['RETRIEVED','INJECTED','REFERENCED','EXECUTED'] AND labels(n)[0] IN ['Method','Snippet']
RETURN n.id AS id, type(e) AS rel, count(DISTINCT r.task) AS tasks`);
  const by = {};
  for (const r of rows) (by[r.id] ??= {})[r.rel] = r.tasks;
  const ids = Object.keys(by).sort((a, b) => (by[b].RETRIEVED ?? 0) - (by[a].RETRIEVED ?? 0));
  $('coverage').innerHTML = `<table><tr><th>node</th><th>retrieved (tasks)</th><th>in an accepted package</th><th>mentioned in code (text match)</th><th>called directly (call log)</th></tr>` +
    ids.map(i => `<tr><td>${esc(i)}</td><td class="n">${by[i].RETRIEVED ?? 0}</td><td class="n">${by[i].INJECTED ?? 0}</td><td class="n">${by[i].REFERENCED ?? 0}</td><td class="n">${by[i].EXECUTED ?? 0}</td></tr>`).join('') + '</table>';
}

// ------------------------------------------------------------------ wiring
function renderStep() {
  const S = steps(current);
  const step = S[stepIdx];
  $('steps').innerHTML = S.map((s, i) => `<button class="${i === stepIdx ? 'on' : ''}${s.ok ? '' : ' none'}" data-i="${i}">${s.title}</button>`).join('') + '<button class="play" id="play">▶ play</button>';
  $('steps').querySelectorAll('button[data-i]').forEach(b => b.addEventListener('click', () => { stopPlay(); stepIdx = +b.dataset.i; renderStep(); }));
  $('play').addEventListener('click', play);
  $('stepdesc').textContent = (step.ok ? '' : '(no record) ') + step.desc;
  draw(current, step);
  sideStep(current, step);
  $('hoodbody').innerHTML = [Q_TRACE, Q_NODES, Q_STRUCT].map(c => `<pre>${esc(c)}</pre>`).join('') +
    (current.cypher.length ? `<p class="ev">Queries the router ran on the host for this task (store/router.db):</p>` + current.cypher.map(c => `<pre>// ${esc(c.purpose)} → ${c.rows} rows\n${esc(c.cypher)}\n${esc(JSON.stringify(c.params))}</pre>`).join('') : '');
}
function stopPlay() { if (timer) { clearInterval(timer); timer = null; } }
function play() { stopPlay(); stepIdx = 0; renderStep(); timer = setInterval(() => { if (stepIdx >= 7) return stopPlay(); stepIdx++; renderStep(); }, 2200); }

function selectRun(id) {
  stopPlay();
  current = trace(id);
  const r = current.run;
  $('runinfo').innerHTML = r.kind === 'route-only' ? 'offline route, not run yet' :
    `${esc(r.version)} · ${r.passed === null || r.passed === undefined ? '<span class="chip notstated">not graded</span>' : `<span class="chip ${r.passed ? 'pass' : 'fail'}">${r.passed ? 'PASS' : 'FAIL'}</span> ${esc(r.tests)}`}${r.routed ? ` · package ${esc(r.route_state)}` : ' · made without the router'}`;
  stepIdx = 0;
  renderStep();
}

async function boot() {
  const t0 = performance.now();
  try {
    await init();
    data = await (await fetch('data/graph.json')).json();
    db = new RelateDb();
    load();
  } catch (e) {
    $('engine').textContent = `Relate could not start: ${e.message}. Serve this folder over http (python3 -m http.server).`;
    $('engine').className = 'engine error';
    return;
  }
  const c = data.meta.counts;
  $('engine').textContent = `Relate is running in your browser: ${c.Method} methods, ${c.Concept} concepts, ${c.APIRef} API cards, ${c.Snippet} functions, ${c.Task} tasks, ${c.edges} edges and ${c.runs} run records loaded in ${Math.round(performance.now() - t0)} ms.`;
  $('engine').className = 'engine ready';
  const runs = q('list runs', 'MATCH (r:Run) RETURN r.id AS id, r.kind AS kind, r.task AS task, r.version AS v, r.passed AS p ORDER BY r.kind DESC, r.task');
  $('run').innerHTML = runs.map(r => `<option value="${esc(r.id)}">${esc(r.kind === 'route-only' ? `${r.task} · offline route` : `${r.task} · ${r.v} run · ${r.p === null || r.p === undefined ? 'not graded' : r.p ? 'pass' : 'fail'}`)}</option>`).join('');
  $('run').addEventListener('change', (e) => selectRun(e.target.value));
  $('api').addEventListener('change', () => current && selectRun(current.run.id));
  $('legend').innerHTML = Object.entries({ Task: 'task', Method: 'method', Concept: 'concept', APIRef: 'API card', Snippet: 'function / check' })
    .map(([k, v]) => `<span><i style="background:${COLOR[k]}"></i>${v}</span>`).join('') +
    '<span>── requires</span><span style="color:var(--snippet)">━ implemented by</span><span style="color:var(--check)">- - validated by</span><span style="color:var(--concept)">··· requires parameter</span><span style="color:var(--bad)">- - on fail (suggested next step)</span><span style="color:var(--route)">- - routed</span>';
  $('footer').textContent = `Graph built from the qfref package of agent version ${(data.meta.qfref || '').split('/').slice(-2, -1)[0] || '?'} (corpus ${data.meta.corpus_hash}). Relate WASM 1.5.0 (Apache-2.0).`;
  const first = runs.find(r => r.id === 'route:evt-pot-var') ?? runs[0];
  $('run').value = first.id;
  selectRun(first.id);
  coverage();
}
boot();

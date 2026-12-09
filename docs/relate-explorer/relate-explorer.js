// relate-explorer: the Lamuir knowledge graph, live in the browser.
//
// Loads the exported graph (369 nodes, 126 relationships) into an in-memory Relate database (Relate WASM) and gives
// you three things: a `run(cypher, params)` function, a Cypher explorer with one-click questions, and a short
// "a check failed, where do I go next?" scene whose rows are computed by Relate when it mounts.
//
// Everything is plain DOM and CSS under the `.rx` class. No framework, no build step, no network beyond this folder.

const HERE = new URL('.', import.meta.url);
const esc = (s) => String(s ?? '').replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
const clamp = (x, a = 0, b = 1) => Math.min(b, Math.max(a, x));
const ease = (x) => { x = clamp(x); return 1 - Math.pow(1 - x, 3); };
const fmtMs = (ms) => `${Math.max(ms, 0.1).toFixed(1)} ms`; // always the measured time (local change in this copy)

// Cypher syntax colouring (keywords, labels and relationship types, parameters)
export const highlight = (q) => esc(q)
  .replace(/\b(OPTIONAL MATCH|MATCH|WHERE|RETURN|DISTINCT|ORDER BY|LIMIT|UNWIND|CREATE|AS|IN|AND|OR|NOT|IS NOT NULL|IS NULL|count|collect|coalesce|labels|type)\b/g, '<i>$1</i>')
  .replace(/(:[A-Z_][A-Za-z_]*)/g, '<b>$1</b>').replace(/(\$[a-z_]+)/g, '<u>$1</u>');

// ---------------------------------------------------------------------------------------------------- the database
// Once the graph is loaded, run() refuses anything that would change it (checked with strings, quoted names and comments removed).
const WRITES = /(?<![.\w$])(CREATE|MERGE|SET|DELETE|DETACH|REMOVE|DROP|FOREACH)\b(?!\s*:)|(?<![.\w$])(LOAD\s+CSV|CALL\s*\{|CALL\s+[\w.]+\s*\()/i;
const bare = (q) => String(q).replace(/\/\/[^\n]*|\/\*[\s\S]*?\*\//g, ' ').replace(/'(?:[^'\\]|\\.)*'|"(?:[^"\\]|\\.)*"|`[^`]*`/g, "''");
const keysOf = (rows) => [...new Set(rows.flatMap((r) => Object.keys(r)))].filter((k) => k !== 'type' && k !== 'src' && k !== 'dst');
const propMap = (v, keys) => '{' + keys.map((k) => `\`${k}\`: ${v}.\`${k}\``).join(', ') + '}';

/**
 * Open the graph in Relate WASM.
 * @param {object} [opts]
 * @param {string|URL} [opts.dataUrl]   graph export, default ./data/graph.json next to this file
 * @param {string|URL} [opts.relateUrl] Relate WASM glue module, default ./vendor/relate/relate.js
 * @param {object} [opts.data]          already-loaded {nodes, edges, meta}; skips the fetch
 * @param {boolean} [opts.readOnly]     default true: after loading, run() refuses queries that write
 * @returns {Promise<{run: Function, data: object, stats: {loadMs: number, queries: number, nodes: number, relationships: number}}>}
 */
export async function openRelate(opts = {}) {
  const t0 = performance.now();
  const mod = await import(/* @vite-ignore */ new URL(opts.relateUrl || 'vendor/relate/relate.js', HERE).href);
  const data = opts.data || await (await fetch(new URL(opts.dataUrl || 'data/graph.json', HERE))).json();
  await mod.default();
  const db = new mod.RelateDb();
  const stats = { loadMs: 0, queries: 0, nodes: data.nodes.length, relationships: data.edges.length };
  let readOnly = false;
  const run = (cypher, params) => {
    if (readOnly && WRITES.test(bare(cypher))) throw new Error('This graph is read-only here. Queries that write (CREATE, MERGE, SET, DELETE, REMOVE, DROP, LOAD, CALL, FOREACH) are not run.');
    const s = performance.now();
    const res = JSON.parse(db.execute(cypher, params ? JSON.stringify(params) : null));
    const ms = performance.now() - s;
    if (res && res.error) throw new Error(res.error);
    const rows = res.rows ?? res.data ?? res;
    stats.queries++;
    return { rows: Array.isArray(rows) ? rows : [], ms };
  };
  const byType = {};
  for (const n of data.nodes) (byType[n.type] ??= []).push(n);
  for (const [t, all] of Object.entries(byType)) {
    const rows = all.map((n) => { const c = { ...n }; if (t === 'Term') delete c.id; return c; });
    run(`UNWIND $rows AS r CREATE (:${t} ${propMap('r', keysOf(rows))})`, { rows });
  }
  const eByType = {};
  for (const e of data.edges) (eByType[e.type] ??= []).push(e);
  for (const [t, rows] of Object.entries(eByType)) {
    const keys = keysOf(rows), props = keys.length ? ' ' + propMap('e', keys) : '';
    if (t === 'TAGGED') run('UNWIND $rows AS e MATCH (a:Method {id: e.src}), (b:Term {name: e.name}) CREATE (a)-[:TAGGED]->(b)', { rows: rows.map((e) => ({ src: e.src, name: e.dst.slice(5) })) });
    else run(`UNWIND $rows AS e MATCH (a {id: e.src}), (b {id: e.dst}) CREATE (a)-[:${t}${props}]->(b)`, { rows });
  }
  stats.loadMs = performance.now() - t0; stats.queries = 0; readOnly = opts.readOnly !== false;
  return { run, data, stats };
}

// The query behind the ask scene: every check, what it reports when it fails, and where the graph sends you next.
export const ASK_CYPHER = `MATCH (m:Method)-[:VALIDATED_BY]->(k:Snippet)\n      -[f:ON_FAIL]->(t)\nRETURN k.name AS check,\n       f.match AS if_it_reports,\n       coalesce(t.package_label,\n                t.label, t.id) AS go_to`;

// ------------------------------------------------------------------------------------------------ one-click questions
export const QUESTIONS = [
  { ask: 'A check failed. Where do I go next?',
    cypher: `MATCH (m:Method)-[:VALIDATED_BY]->(k:Snippet)-[f:ON_FAIL]->(t)\nRETURN k.name AS check,\n       CASE WHEN f.match = '.' THEN 'any failure' ELSE f.match END AS if_it_reports,\n       coalesce(t.package_label, t.label, t.id) AS go_to, f.action AS then_do` },
  { ask: 'From two phrases in a task to the whole briefing',
    cypher: `MATCH (t:Term)<-[:TAGGED]-(m:Method)-[:REQUIRES*0..2]->(d:Method)\nWHERE t.name IN ['GARCH-EVT', 'Kupiec'] AND d.package IS NOT NULL\nOPTIONAL MATCH (d)-[:IMPLEMENTED_BY]->(f:Snippet)\nOPTIONAL MATCH (d)-[:VALIDATED_BY]->(k:Snippet)-[x:ON_FAIL]->(r)\nRETURN d.package_label AS method, collect(DISTINCT f.name) AS calls,\n       collect(DISTINCT k.name) AS checks, collect(DISTINCT x.match) AS recovers_from` },
  { ask: 'Two hops: what does extreme-loss risk pull in?',
    cypher: `MATCH (m:Method {id: 'method_evt_pot_tail_risk'})-[rs:REQUIRES*1..2]->(s:Method)\nWHERE s.package IS NOT NULL\nRETURN s.package_label AS method, [r IN rs | r.provides] AS provides, [r IN rs | r.when] AS when` },
  { ask: 'What must I decide before fitting a volatility model?',
    cypher: `MATCH (m:Method {id: 'garch_fit_algorithm'})-[e:REQUIRES_PARAMETER]->(c:Concept)\nRETURN e.param AS decision, e.why AS why, c.label AS defined_in` },
  { ask: 'Which tested function computes each method?',
    cypher: `MATCH (m:Method)-[e:IMPLEMENTED_BY]->(s:Snippet)\nRETURN m.package_label AS method, e.call AS call` },
  { ask: 'Which phrases trigger which method?',
    cypher: `MATCH (m:Method)-[:TAGGED]->(t:Term)\nRETURN m.package_label AS method, collect(t.name) AS phrases` },
  { ask: 'What is in the graph?',
    cypher: `MATCH (n) RETURN labels(n)[0] AS label, count(*) AS nodes ORDER BY nodes DESC` },
];

const clip = (s, n = 600) => (s.length > n ? s.slice(0, n - 1).trimEnd() + '…' : s);
// A list (an array, or a plain "a|b|c" alternation such as ON_FAIL.match) is shown as separate chips, never joined with a bare "|".
const parts = (v) => (Array.isArray(v) ? v.flatMap(parts) : v === null || v === undefined || v === '' ? []
  : typeof v === 'object' ? [JSON.stringify(v)] : typeof v === 'string' && v.includes('|') && !/[()[\]\\^$*+?{}]/.test(v) ? v.split('|').map((x) => x.trim()).filter(Boolean) : [String(v)]);
const cell = (v) => { const ps = parts(v); return ps.length > 1 || Array.isArray(v) ? ps.map((x) => `<span class="rx-chipv">${esc(clip(x))}</span>`).join(' ') : esc(clip(ps[0] ?? '')); };
export function tableHtml(rows, limit = 60) {
  if (!rows.length) return '<p class="rx-empty">no rows</p>';
  const ks = Object.keys(rows[0]);
  return `<table class="rx-table"><tr>${ks.map((k) => `<th>${esc(k)}</th>`).join('')}</tr>${rows.slice(0, limit).map((r) => `<tr>${ks.map((k) => `<td>${cell(r[k])}</td>`).join('')}</tr>`).join('')}</table>`;
}

/**
 * Mount the Cypher explorer: one-click questions, an editable query box and a results table.
 * @param {HTMLElement} el
 * @param {{run: Function, stats?: object}} graph  the object returned by openRelate (anything with run(cypher) works)
 * @param {object} [opts] {title, subtitle, questions, first}  `first` is the index of the question run on mount (-1 for none)
 * @returns {{ask: (i: number) => void, run: (cypher?: string) => object, destroy: () => void}}
 */
export function mountExplorer(el, graph, opts = {}) { return deferred(el, graph, opts, explorer, 'rx-explorer'); }
function explorer(el, graph, opts) {
  const qs = opts.questions || QUESTIONS, st = graph.stats || {};
  el.classList.add('rx', 'rx-explorer'); if (opts.theme) el.dataset.rxTheme = opts.theme;
  el.innerHTML = `<div class="rx-head"><b>${esc(opts.title || 'Ask the graph')}</b><span>${esc(graph.offline ? `${graph.offline} The one-click questions show answers saved from the same queries.` : opts.subtitle || `Relate is running in this tab${st.nodes ? ` · ${st.nodes} nodes · ${st.relationships} relationships` : ''}. Every answer is computed here.`)}</span></div>
    <div class="rx-qs">${qs.map((q, k) => `<button type="button" data-k="${k}">${esc(q.ask)}</button>`).join('')}</div>
    <div class="rx-editor"><pre class="rx-hl" aria-hidden="true"></pre><textarea class="rx-q" spellcheck="false" aria-label="Cypher query"></textarea></div>
    <div class="rx-bar"><button type="button" class="rx-run">Run in Relate</button><span class="rx-meta"></span></div>
    <div class="rx-out"></div>`;
  const $ = (s) => el.querySelector(s), ta = $('.rx-q'), hl = $('.rx-hl');
  const paint = () => { hl.innerHTML = highlight(ta.value) + '\n'; ta.style.height = 'auto'; ta.style.height = ta.scrollHeight + 2 + 'px'; };
  const run = (cypher) => {
    if (cypher !== undefined) { ta.value = cypher; paint(); }
    try {
      const r = graph.run(ta.value);
      const cap = opts.limit || 60, n = r.rows.length;
      $('.rx-meta').textContent = `${n > cap ? `showing ${cap} of ${n} rows` : `${n} row${n === 1 ? '' : 's'}`} · ${graph.offline ? 'saved answer, not computed in this tab' : `${fmtMs(r.ms)} · computed in this tab`}`;
      $('.rx-meta').classList.remove('rx-bad'); $('.rx-out').innerHTML = tableHtml(r.rows, cap); return r;
    } catch (e) { $('.rx-meta').textContent = graph.offline ? 'Relate is not running here' : 'Relate could not run that'; $('.rx-meta').classList.add('rx-bad'); $('.rx-out').innerHTML = `<pre class="rx-err">${esc(e.message)}</pre>`; return null; }
  };
  const ask = (k) => { for (const b of el.querySelectorAll('.rx-qs button')) b.classList.toggle('on', +b.dataset.k === k); return run(qs[k].cypher); };
  const onClick = (e) => { const b = e.target.closest('.rx-qs button'); if (b) ask(+b.dataset.k); else if (e.target.closest('.rx-run')) run(); };
  const onKey = (e) => { if ((e.metaKey || e.ctrlKey) && e.key === 'Enter') { e.preventDefault(); run(); } };
  const onScroll = () => { hl.scrollTop = ta.scrollTop; hl.scrollLeft = ta.scrollLeft; };
  el.addEventListener('click', onClick); ta.addEventListener('keydown', onKey); ta.addEventListener('input', paint); ta.addEventListener('scroll', onScroll);
  const first = opts.first ?? 0;
  if (first >= 0) ask(first); else { ta.value = qs[0].cypher; paint(); }
  return { ask, run, destroy() { el.removeEventListener('click', onClick); el.innerHTML = ''; el.classList.remove('rx', 'rx-explorer'); } };
}

/**
 * Mount the "A check failed. Where do I go next?" scene (about 8 seconds).
 * The query runs in Relate when the scene mounts and again on every play(); the rows on screen are its real result.
 * The scene is a pure function of time: seek(t) renders any moment exactly, which makes frame capture deterministic.
 * @param {HTMLElement} el
 * @param {{run: Function}} graph
 * @param {object} [opts] {kicker, question, cypher, duration, columns, featured}  `featured` is a regex that marks the row to spotlight
 * @returns {{duration: number, result: object, seek: (t: number) => void, play: () => Promise<void>, stop: () => void, destroy: () => void}}
 */
export function mountAskScene(el, graph, opts = {}) { return deferred(el, graph, opts, askScene, 'rx-scene'); }
function askScene(el, graph, opts) {
  const Q = QUESTIONS[0], cypher = opts.cypher || ASK_CYPHER, duration = opts.duration || 8;
  const featured = opts.featured || /check units/;
  const heads = opts.columns || ['check', 'if it reports', 'go to'];
  if (!graph.offline) graph.run(cypher); // first run warms the engine up, the next one is the one shown
  let result = graph.run(cypher), raf = 0;
  const short = (v, n = 30) => { const x = String(v ?? '').split('|')[0]; return x.length < 3 ? null : (x.length > n ? x.slice(0, n - 1) + '…' : x); };
  const build = () => {
    const rows = [...result.rows].sort((a, b) => (featured.test(String(Object.values(b)[1])) ? 1 : 0) - (featured.test(String(Object.values(a)[1])) ? 1 : 0));
    el.classList.add('rx', 'rx-scene'); if (opts.theme) el.dataset.rxTheme = opts.theme;
    el.innerHTML = `<div class="rx-s-in">
      <div class="rx-kicker" data-at="0.1">${esc(graph.offline ? 'Relate has not loaded here. Saved answer from this query.' : opts.kicker || 'Not an animation. The real graph, in this tab.')}</div>
      <div class="rx-ask" data-at="0.4"><span>Ask Relate</span>${esc(opts.question || Q.ask)}</div>
      <div class="rx-pair">
        <pre class="rx-code" data-at="1.1"><code data-type="1.3,2.9"></code></pre>
        <div class="rx-rows" data-at="3.1"><div class="rx-rmeta">${result.rows.length} rows · ${graph.offline ? 'saved answer' : `${fmtMs(result.ms)} · computed in this tab`}</div>
          <table><tr data-at="3.3">${heads.map((h) => `<th>${esc(h)}</th>`).join('')}</tr>${rows.map((r, k) => { const v = Object.values(r), m = short(v[1]);
            return `<tr data-at="${(3.5 + k * 0.24).toFixed(2)}"${featured.test(String(v[1])) ? ' class="rx-feat" data-glow="5.4"' : ''}><td>${esc(short(v[0], 26))}</td><td class="rx-w">${m ? `“${esc(m)}”` : 'any failure'}</td><td class="rx-g">→ ${esc(short(v[2], 28))}</td></tr>`; }).join('')}</table></div>
      </div>
      <div class="rx-foot" data-at="5.6">A plan B that is data: <b>(check)-[:ON_FAIL]-&gt;(where to go next)</b></div></div>`;
    el.querySelector('[data-type]').dataset.src = cypher;
  };
  const seek = (t) => {
    for (const n of el.querySelectorAll('[data-at]')) {
      const p = ease((t - +n.dataset.at) / 0.5);
      n.style.opacity = p.toFixed(3); n.style.transform = `translateY(${((1 - p) * 12).toFixed(1)}px)`;
      if (n.dataset.glow) n.classList.toggle('rx-on', t >= +n.dataset.glow);
    }
    const c = el.querySelector('[data-type]'), [a, b] = c.dataset.type.split(',').map(Number), src = c.dataset.src;
    const k = Math.round(src.length * clamp((t - a) / (b - a)));
    c.innerHTML = highlight(src.slice(0, k)) + (k < src.length ? '<span class="rx-caret"></span>' : '') + `<span class="rx-ghost">${esc(src.slice(k))}</span>`;
  };
  const stop = () => cancelAnimationFrame(raf);
  const play = () => new Promise((done) => {
    stop(); result = graph.run(cypher); build(); const t0 = performance.now();
    const tick = () => { const t = (performance.now() - t0) / 1000; seek(Math.min(t, duration)); if (t < duration) raf = requestAnimationFrame(tick); else done(); };
    tick();
  });
  build(); seek(opts.startAt ?? duration);
  return { duration, get result() { return result; }, seek, play, stop, destroy() { stop(); el.innerHTML = ''; el.classList.remove('rx', 'rx-scene'); } };
}

// ------------------------------------------------------------------------------------------- loading and fallback
// Both mount functions also accept a promise for the graph, so a page can mount before Relate has loaded:
//   mountExplorer(el, openRelate())
// While the promise is pending the element shows "Loading Relate…". If it has not resolved after opts.timeout
// milliseconds (default 20000), or it rejects, the element shows answers saved from the same queries
// (data/precomputed.json), says so plainly, and switches to the live graph if Relate arrives later.
async function savedGraph(why, url) {
  const saved = await (await fetch(new URL(url || 'data/precomputed.json', HERE))).json();
  return { offline: why, stats: {}, run(cypher) {
    const rows = saved.answers[cypher] || saved.answers[String(cypher).trim()];
    if (!rows) throw new Error('Only the one-click questions have saved answers. Reload the page to try loading Relate again.');
    return { rows, ms: 0 };
  } };
}
function deferred(el, graph, opts, mount, cls) {
  if (!graph || typeof graph.then !== 'function') return mount(el, graph, opts);
  let inner = null, dead = false, live = false, timer = 0;
  const show = (g) => { if (dead) return; if (inner) inner.destroy(); inner = mount(el, g, opts); };
  const fallback = (why) => { if (dead || live || inner) return;
    savedGraph(why, opts.savedUrl).then((g) => { if (!live && !inner) show(g); },
      () => { if (!dead && !live) el.innerHTML = `<div class="rx-loading rx-failed">${esc(why)}</div>`; }); };
  el.classList.add('rx', cls); if (opts.theme) el.dataset.rxTheme = opts.theme;
  el.innerHTML = '<div class="rx-loading"><span class="rx-spin"></span>Loading Relate…</div>';
  timer = setTimeout(() => fallback('Relate is taking a long time to load in this tab.'), opts.timeout ?? 20000);
  const ready = Promise.resolve(graph).then((g) => { clearTimeout(timer); live = true; show(g); return g; },
    (e) => { clearTimeout(timer); fallback('Relate could not start in this browser.'); throw e; });
  ready.catch(() => {});
  const call = (name, miss) => (...a) => (inner ? inner[name](...a) : miss);
  return { ready, ask: call('ask', null), run: call('run', null), seek: call('seek'), stop: call('stop'),
    play: (...a) => (inner && inner.play ? inner.play(...a) : ready.then(() => inner.play(...a))),
    get duration() { return inner ? inner.duration : opts.duration || 8; }, get result() { return inner ? inner.result : null; },
    get live() { return live; },
    destroy() { dead = true; clearTimeout(timer); if (inner) inner.destroy(); else { el.innerHTML = ''; el.classList.remove('rx', cls); } } };
}

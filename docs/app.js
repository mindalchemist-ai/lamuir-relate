/* Case File B — engine + scene builders. No dependencies. */
(() => {
'use strict';
const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const el = (tag, cls, html) => { const e = document.createElement(tag); if (cls) e.className = cls; if (html != null) e.innerHTML = html; return e; };
const SVGNS = 'http://www.w3.org/2000/svg';
const stage = $('#stage');
const Q = new URLSearchParams(location.search);
const G = window.GRAPH, ST = window.STORY;

/* ---------- seeded random ---------- */
function rng(seed) { let s = seed >>> 0; return () => { s = (s + 0x6D2B79F5) | 0; let t = Math.imul(s ^ (s >>> 15), 1 | s); t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t; return ((t ^ (t >>> 14)) >>> 0) / 4294967296; }; }

/* ---------- stage scaling ---------- */
let scale = 1;
/* ?ar=32 wraps the 16:9 stage in a 3:2 frame (1920x1280): a title band above, a caption band below */
const AR32 = new URLSearchParams(location.search).get('ar') === '32';
let frame = null;
if (AR32) {
  frame = document.createElement('div'); frame.id = 'frame';
  stage.parentNode.insertBefore(frame, stage);
  const top = document.createElement('div'); top.id = 'band-top';
  top.innerHTML = '<span class="bt-l">CASE FILE B</span><span class="bt-c">The Number That Looked Right</span><span class="bt-r">LAMUIR <i>×</i> RELATE <small>· embedded graph, no server</small></span>';
  const bot = document.createElement('div'); bot.id = 'band-bot';
  frame.appendChild(top); frame.appendChild(stage); frame.appendChild(bot);
  document.body.classList.add('ar32');
  bot.appendChild(document.getElementById('caption')); bot.appendChild(document.getElementById('progress'));
}
function fit() {
  if (AR32) { scale = Math.min(innerWidth / 1920, innerHeight / 1280); frame.style.transform = `scale(${scale})`; return; }
  scale = Math.min(innerWidth / 1920, innerHeight / 1080);
  stage.style.transform = `scale(${scale})`;
}
addEventListener('resize', fit); fit();
function rectOf(node) { // rect in stage coordinates
  const s = stage.getBoundingClientRect(), r = node.getBoundingClientRect();
  return { x: (r.left - s.left) / scale, y: (r.top - s.top) / scale, w: r.width / scale, h: r.height / scale };
}

/* ---------- timers that die on scene reset ---------- */
let timers = [], instant = false;
function later(fn, ms) { if (instant || ms <= 0) { fn(); return; } const id = setTimeout(() => { timers = timers.filter(t => t !== id); fn(); }, ms / speed); timers.push(id); }
function killTimers() { timers.forEach(clearTimeout); timers = []; }
const speed = parseFloat(Q.get('speed') || '1');
/* Two narrations: the submission video (?cut=video, and the render harness) and the interactive page. */
const VIDEO = Q.get('cut') === 'video' || Q.get('hold') === '1';
document.documentElement.classList.toggle('cut-video', VIDEO);

/* ---------- strings ---------- */
function sagPath(a, b, sagK = 0.09, sagMin = 14) {
  const dx = b.x - a.x, dy = b.y - a.y, d = Math.hypot(dx, dy);
  const sag = sagMin + d * sagK;
  return `M${a.x.toFixed(1)},${a.y.toFixed(1)} Q${((a.x + b.x) / 2).toFixed(1)},${((a.y + b.y) / 2 + sag).toFixed(1)} ${b.x.toFixed(1)},${b.y.toFixed(1)}`;
}
function addString(svg, a, b, cls, opts = {}) {
  const p = document.createElementNS(SVGNS, 'path');
  p.setAttribute('d', sagPath(a, b, opts.sagK, opts.sagMin));
  p.setAttribute('class', cls);
  svg.appendChild(p);
  const len = p.getTotalLength();
  p._len = len;
  if (!opts.dashed) { p.style.strokeDasharray = len; p.style.strokeDashoffset = len; }
  else { p.style.opacity = 0; }
  p._draw = (delay = 0) => later(() => { if (opts.dashed) p.style.opacity = ''; else p.style.strokeDashoffset = 0; }, delay);
  p._hide = () => { if (opts.dashed) p.style.opacity = 0; else p.style.strokeDashoffset = len; };
  return p;
}

/* ---------- dots ---------- */
function buildDots(id, n) { const d = $(id); d.innerHTML = ''; for (let i = 0; i < n; i++) d.appendChild(el('i')); }
function lightDots(id, gap = 45, start = 0) { $$(id + ' i').forEach((d, i) => later(() => d.classList.add('on'), start + i * gap)); }
function clearDots(id) { $$(id + ' i').forEach(d => d.classList.remove('on')); }
buildDots('#dots-promised', 10); buildDots('#dots-delivered', 25); buildDots('#dots-evt', 12);

/* ---------- terminal ---------- */
const termBody = $('#term-body');
ST.terminal.forEach(([t, c]) => { const s = el('span', c); s.textContent = t + '\n'; termBody.appendChild(s); });

/* ---------- lineup ---------- */
const suspectsEl = $('#suspects');
ST.suspects.forEach(s => {
  const b = el('button', 'suspect');
  b.innerHTML = `<div class="plac"><span>SUSPECT</span><span>№ ${s.n}</span></div><code></code><div class="alibi">${s.alibi}</div>
    <div class="trap">${s.trap}<small>graph: ${s.clue}</small></div><div class="trap-tag">TRAP</div>`;
  $('code', b).textContent = s.code;
  b.addEventListener('click', () => {
    if (state.mode !== 'explore') return;
    b.classList.add('guilty');
    if ($$('.suspect.guilty').length === ST.suspects.length && cur.si === idx('lineup') && cur.st < 3) go(cur.si, 3);
  });
  suspectsEl.appendChild(b);
});

/* ---------- wide board: 369 real nodes ---------- */
const cardsLayer = $('#cards-layer'), wideSvg = $('#wide-strings');
const wide = { nodes: [], paths: [] };
(function buildWide() {
  const R = rng(20114);
  const jit = k => (R() - 0.5) * k;
  const grids = {
    Task:    { x0: 88,   y0: 268, cols: 5,  dx: 50, dy: 37 },
    Term:    { x0: 378,  y0: 280, cols: 3,  dx: 42, dy: 70 },
    Method:  { x0: 528,  y0: 268, cols: 12, dx: 52, dy: 66 },
    Concept: { x0: 1196, y0: 290, cols: 2,  dx: 50, dy: 78 },
    Snippet: { x0: 1322, y0: 268, cols: 4,  dx: 47, dy: 66 },
    APIRef:  { x0: 1538, y0: 268, cols: 7,  dx: 45, dy: 50 },
    Meta:    { x0: 1218, y0: 930, cols: 1,  dx: 0,  dy: 0 },
  };
  const count = {};
  // shuffle methods so the five package hubs sit inside the grid, not in a row
  const order = G.nodes.map((n, i) => i);
  const hubs = new Set(G.nodes.filter(n => n[4]).map(n => n[0]));
  const hubSlots = { garch_fit_algorithm: 28, method_evt_pot_tail_risk: 55, method_var_backtest_coverage: 79, method_dcc_garch: 44, filing_state_and_context: 91 };
  const methodIdx = order.filter(i => G.nodes[i][1] === 'Method' && !hubs.has(G.nodes[i][0]));
  const slots = [...Array(115).keys()].filter(s => !Object.values(hubSlots).includes(s));
  const slotOf = {};
  methodIdx.forEach((i, k) => slotOf[i] = slots[k]);
  G.nodes.forEach((n, i) => { if (hubs.has(n[0])) slotOf[i] = hubSlots[n[0]]; });
  G.nodes.forEach((n, i) => {
    const kind = n[1], g = grids[kind];
    const k = kind === 'Method' ? slotOf[i] : (count[kind] = (count[kind] || 0) + 1) - 1;
    const bx = g.x0 + (k % g.cols) * g.dx + jit(12), by = g.y0 + Math.floor(k / g.cols) * g.dy + jit(12), br = jit(14);
    const isCard = kind === 'Method' || kind === 'Concept' || kind === 'APIRef';
    // pile: a messy heap on the right of the desk
    const a = R() * Math.PI * 2, rad = Math.sqrt(R()) * 1;
    const px = 1330 + Math.cos(a) * rad * 470 + jit(60), py = 520 + Math.sin(a) * rad * 330 + jit(40), pr = jit(170);
    const e = el('div', `mc k-${kind}${isCard ? ' card' : ''}${hubs.has(n[0]) ? ' hub' : ''}`);
    e.dataset.i = i;
    e.style.transitionDelay = (R() * 0.9).toFixed(2) + 's';
    cardsLayer.appendChild(e);
    wide.nodes.push({ e, kind, bx, by, br, px, py, pr, isCard, n });
  });
  wide.set = (mode) => wide.nodes.forEach(o => {
    const pile = mode === 'pile' && o.isCard;
    o.e.style.transform = pile ? `translate(${o.px}px,${o.py}px) rotate(${o.pr}deg) scale(1.5)` : `translate(${o.bx}px,${o.by}px) rotate(${o.br}deg)`;
  });
  wide.set('pile');
  { const wired = new Set(); G.edges.forEach(ed => { wired.add(ed[1]); wired.add(ed[2]); }); wide.nodes.forEach((o, i) => { if (!wired.has(i)) o.e.classList.add('unwired'); }); }
  G.edges.forEach((ed, k) => {
    const a = wide.nodes[ed[1]], b = wide.nodes[ed[2]];
    const p = addString(wideSvg, { x: a.bx + 17, y: a.by - 1 }, { x: b.bx + 17, y: b.by - 1 }, 'w t-' + ed[0], { sagK: 0.05, sagMin: 6 });
    p._ed = ed; wide.paths.push(p);
  });
  // legend
  const kinds = [['Method', 115, '#fbf6e9', 'playbooks'], ['Concept', 16, '#cfe2f7', 'conventions'], ['APIRef', 85, '#dedbd3', 'library refs'], ['Snippet', 39, '#cdeedd', 'tested code'], ['Term', 27, '#ffd94d', 'tip-off phrases'], ['Task', 86, '#e3c48a', 'cases'], ['Meta', 1, '#3a3a3a', 'version stamp']];
  const lg = $('#wide-legend');
  kinds.forEach(([k, n, c, h]) => {
    const chip = el('div', 'chip', `<i style="background:${c}"></i>${n} ${k} <small>${h}</small>`);
    chip.addEventListener('click', () => {
      const on = !chip.classList.contains('on');
      $$('.chip', lg).forEach(x => x.classList.remove('on'));
      chip.classList.toggle('on', on);
      wide.nodes.forEach(o => o.e.classList.toggle('dimmed', on && o.kind !== k));
      wide.paths.forEach(p => { const a = G.nodes[p._ed[1]][1], b = G.nodes[p._ed[2]][1]; p.classList.toggle('dimmed', on && a !== k && b !== k); });
    });
    lg.appendChild(chip);
  });
  // tooltip
  const tip = $('#tip');
  cardsLayer.addEventListener('mousemove', ev => {
    const t = ev.target.closest('.mc'); if (!t) { tip.classList.remove('on'); return; }
    const n = G.nodes[+t.dataset.i], kh = ST.kindHuman[n[1]] || [n[1], ''];
    tip.innerHTML = `<i>${kh[0]} — ${kh[1]}</i><b>${n[2]}</b>${n[3] ? n[3] : ''}`;
    const r = rectOf(t); tip.style.left = Math.min(r.x + 30, 1470) + 'px'; tip.style.top = Math.min(r.y + 34, 900) + 'px';
    tip.classList.add('on');
  });
  cardsLayer.addEventListener('mouseleave', () => tip.classList.remove('on'));
})();
function countUp(node, to, ms) {
  if (instant) { node.textContent = to; return; }
  const t0 = performance.now();
  const tick = (t) => { const k = Math.min(1, (t - t0) / ms), v = Math.round(to * (1 - Math.pow(1 - k, 3))); node.textContent = v; if (k < 1 && node._run === tick) requestAnimationFrame(tick); };
  node._run = tick; requestAnimationFrame(tick);
}

/* ---------- close-up board (trail) ---------- */
const trail = { cards: {}, strings: [], tags: [], slips: [], built: false };
(function buildTrailStatic() {
  const layer = $('#trail-layer');
  const cs = ST.caseSheet;
  const sheet = el('div', 'sheet', `<div class="pin"></div><h3>${cs.title}</h3><div class="sub">${cs.sub}</div>` + cs.lines.map(l => `<p>${l}</p>`).join('') + '<div class="sheet-foot">QF-Bench · graded by 6 hidden tests</div>');
  Object.assign(sheet.style, { left: cs.x + 'px', top: cs.y + 'px', width: cs.w + 'px', minHeight: cs.h + 'px' });
  sheet.dataset.rot = cs.rot;
  layer.appendChild(sheet); trail.sheet = sheet;
  for (const [key, n] of Object.entries(ST.nodes)) {
    const kh = ST.kindHuman[n.kind];
    const c = el('div', `tc k-${n.kind}`, `<div class="pin"></div><div class="kind">${kh[0]}</div><div class="ttl">${n.title}</div>${n.sub ? `<div class="sub">${n.sub}</div>` : ''}`);
    Object.assign(c.style, { left: n.x + 'px', top: n.y + 'px', width: n.w + 'px', minHeight: n.h + 'px', transform: `rotate(${n.rot}deg) scale(.7)` });
    c.dataset.key = key;
    c.addEventListener('click', () => openDrawer(key));
    layer.appendChild(c); trail.cards[key] = c;
  }
  ST.slips.forEach((s, si) => {
    const d = el('div', 'slip' + (s.filled ? ' filled' : '') + (si % 2 ? ' odd' : ''), `<div class="pin"></div><div class="p">${s.param}</div><div class="q">${s.q}</div><div class="e">${s.ev}</div>`);
    Object.assign(d.style, { left: s.x + 'px', top: s.y + 'px' }); d.dataset.rot = s.rot;
    d.style.transform = `rotate(${s.rot}deg) scale(.6)`;
    d.addEventListener('click', () => { if (s.mark) { const m = $(`mark[data-p="${s.mark}"]`, trail.sheet); if (m) { m.classList.remove('flash'); void m.offsetWidth; m.classList.add('flash'); } } });
    layer.appendChild(d); trail.slips.push(d);
  });
  trail.note = el('div', 'trail-note', '<em>TRAP № 3 · FLAGGED</em>the config says <b>0.99</b><br>the function wants <b>0.01</b><br><small>two hops from the word “Kupiec”</small>'); layer.appendChild(trail.note);
})();
function trailAnchor(a) {
  if (a.mark) { const m = $(`mark[data-t="${a.mark}"]`, trail.sheet), r = rectOf(m); return { x: r.x + r.w + 2, y: r.y + r.h / 2 }; }
  if (a.slip != null) { const s = ST.slips[a.slip]; return { x: s.x + 118, y: s.y + 5 }; }
  const n = ST.nodes[a.n], h = trail.cards[a.n].offsetHeight, s = a.s || 't';
  let x = n.x + n.w / 2, y = n.y + h / 2;
  if (s.includes('l')) x = n.x + 3; if (s.includes('r')) x = n.x + n.w - 3;
  if (s.includes('t')) y = n.y + 3; if (s.includes('b')) y = n.y + h - 3;
  if (s === 'tl' || s === 'bl') x = n.x + 10; if (s === 'br' || s === 'tr') x = n.x + n.w - 10;
  return { x: x + (a.dx || 0), y: y + (a.dy || 0) };
}
function polyPath(pts, sagK, sagMin) {
  let d = `M${pts[0].x.toFixed(1)},${pts[0].y.toFixed(1)}`;
  for (let i = 1; i < pts.length; i++) { const a = pts[i - 1], b = pts[i], dist = Math.hypot(b.x - a.x, b.y - a.y), sag = sagMin + dist * sagK; d += ` Q${((a.x + b.x) / 2).toFixed(1)},${((a.y + b.y) / 2 + sag).toFixed(1)} ${b.x.toFixed(1)},${b.y.toFixed(1)}`; }
  return d;
}
function buildTrailStrings() { // needs layout, so built lazily when the scene is first shown
  if (trail.built) return; trail.built = true;
  const svg = $('#trail-strings'), tags = $('#trail-tags');
  const keepT = camEl.style.transform, keepTr = camEl.style.transition; camEl.style.transition = 'none'; camEl.style.transform = 'none';
  const sheetT = trail.sheet.style.transform, sheetTr = trail.sheet.style.transition; trail.sheet.style.transition = 'none'; trail.sheet.style.transform = `rotate(${ST.caseSheet.rot}deg)`; void camEl.offsetWidth;
  const seen = {};
  ST.edges.forEach(ed => {
    const pts = ed.pts.map(trailAnchor);
    const dashed = ed.type === 'MENTIONS' || ed.type === 'ON_FAIL';
    const flat = ed.flat || ed.type === 'MENTIONS';
    const p = document.createElementNS(SVGNS, 'path');
    p.setAttribute('d', polyPath(pts, flat ? 0 : 0.07, flat ? 0 : 9));
    p.setAttribute('class', `str t-${ed.type}${ed.thin ? ' thin' : ''}`);
    svg.appendChild(p);
    const len = p.getTotalLength(); p._len = len;
    if (!dashed) { p.style.strokeDasharray = len; p.style.strokeDashoffset = len; } else p.style.opacity = 0;
    const dots = [];
    if (ed.type !== 'MENTIONS') [pts[0], pts[pts.length - 1]].forEach(pt => { const c = document.createElementNS(SVGNS, 'circle'); c.setAttribute('cx', pt.x); c.setAttribute('cy', pt.y); c.setAttribute('r', ed.thin ? 4 : 6); c.setAttribute('class', `pindot t-${ed.type}`); c.style.opacity = 0; svg.appendChild(c); dots.push(c); });
    p._draw = (delay = 0) => later(() => { if (dashed) p.style.opacity = ''; else p.style.strokeDashoffset = 0; dots.forEach(c => c.style.opacity = 1); }, delay);
    p._hide = () => { if (dashed) p.style.opacity = 0; else p.style.strokeDashoffset = len; dots.forEach(c => c.style.opacity = 0); };
    p._ed = ed; trail.strings.push(p);
    const mk = (t, cls, html, dx = 0, dy = 0) => { const pt = p.getPointAtLength(len * t); const g = el('div', cls, html); g.style.left = (pt.x + dx) + 'px'; g.style.top = (pt.y + dy) + 'px'; g._step = ed.step; tags.appendChild(g); trail.tags.push(g); return g; };
    if (!ed.thin && !ed.nolab && !seen[ed.type] && ed.type !== 'MENTIONS') {
      seen[ed.type] = 1;
      const g = mk(ed.labAt || 0.5, `etag t-${ed.type}`, `:${ed.type}`, ed.labDx || 0, ed.labDy || 0);
      g.title = ST.edgeHuman[ed.type];
    }
    if (ed.tag) mk(ed.tagAt || 0.5, 'etag note', ed.tag, ed.tagDx || 0);
  });
  trail.sheet.style.transform = sheetT; camEl.style.transform = keepT; void camEl.offsetWidth; trail.sheet.style.transition = sheetTr; camEl.style.transition = keepTr;
}
const camEl = $('#trail-cam');
function trailCam(c) {
  const [cx, cy, s] = ST.cams[c];
  let tx = 960 - cx * s, ty = 500 - cy * s;
  tx = Math.min(0, Math.max(1920 - 1920 * s, tx)); ty = Math.min(0, Math.max(1080 - 1080 * s, ty));
  camEl.style.transform = `translate(${tx.toFixed(1)}px,${ty.toFixed(1)}px) scale(${s})`;
}
function trailStep(k, c, hero) {
  if (k !== 6) liveHide();
  closeDrawer();
  buildTrailStrings();
  if (c != null) trailCam(c);
  const last = ST.trailSteps.length - 1;
  trail.sheet.classList.add('show'); trail.sheet.style.transform = `rotate(${ST.caseSheet.rot}deg)`;
  Object.entries(ST.nodes).forEach(([key, n]) => {
    const c = trail.cards[key], on = n.step <= k;
    if (on && !c.classList.contains('show')) later(() => { c.classList.add('show'); c.style.transform = `rotate(${n.rot}deg)`; }, n.step === k ? 250 + Math.random() * 350 : 0);
  });
  $$('mark', trail.sheet).forEach(m => { if (m.dataset.t && k >= 1) m.classList.add('hit-t'); if (m.dataset.p && k >= 3) m.classList.add('hit-p'); });
  let i = 0;
  trail.strings.forEach(p => {
    const s = p._ed.step;
    if (s === k) p._draw(p._ed.type === 'MENTIONS' ? 100 : 450 + (i++) * 140);
    else if (s < k) p._draw(0);
    p.classList.toggle('faded', s < k && (k !== last || state.mode === 'auto') && !(k === 1));
  });
  trail.tags.forEach(g => { if (g._step <= k) g.classList.add('show'); g.style.opacity = (g._step < k && k !== last) ? 0.35 : ''; });
  trail.slips.forEach((d, i) => d.classList.toggle('hero', k === 3 && i === (hero == null ? 4 : hero)));
  trail.note.classList.toggle('show', k === 3 && hero === 5);
  Object.entries(trail.cards).forEach(([key, c]) => c.classList.toggle('dim', k === 3 && hero === 5 && !['m_var', 't_kupiec', 'c_var'].includes(key)));
  trail.slips.forEach((d, i) => d.classList.toggle('dim', k === 3 && hero === 5 && i < 4));
  if (k >= 3) trail.slips.forEach((d, j) => later(() => { d.classList.add('show'); d.style.transform = `rotate(${d.dataset.rot}deg)`; }, k === 3 ? 700 + j * 260 : 0));
  const q = ST.trailSteps[k];
  $('#q-edge').textContent = q.edge ? ':' + q.edge : 'CASE';
  $('#q-human').textContent = q.human; $('#q-cypher').textContent = q.cypher; $('#q-rows').textContent = q.rows ? '→ ' + q.rows : '';
}
function trailReset() {
  liveHide();
  camEl.style.transform = '';
  trail.sheet.classList.remove('show'); trail.sheet.style.transform = ''; trail.note.classList.remove('show');
  Object.entries(ST.nodes).forEach(([key, n]) => { const c = trail.cards[key]; c.classList.remove('show', 'sel'); c.style.transform = `rotate(${n.rot}deg) scale(.7)`; });
  $$('mark', trail.sheet).forEach(m => m.classList.remove('hit-t', 'hit-p', 'flash'));
  trail.strings.forEach(p => { p._hide(); p.classList.remove('faded'); });
  trail.tags.forEach(g => { g.classList.remove('show'); g.style.opacity = ''; });
  trail.slips.forEach(d => { d.classList.remove('show', 'hero'); d.style.transform = `rotate(${d.dataset.rot}deg) scale(.6)`; });
  closeDrawer();
}
function openDrawer(key) {
  if (state.mode !== 'explore') return;
  const n = ST.nodes[key], d = ST.details[key] || { line: '', facts: [] }, kh = ST.kindHuman[n.kind];
  const out = ST.edges.filter(e => e.from === key && e.type !== 'MENTIONS').map(e => `<b>—[:${e.type}]→</b> ${ST.nodes[e.to].title}`);
  const inn = ST.edges.filter(e => e.to === key && e.type !== 'MENTIONS').map(e => `${ST.nodes[e.from] ? ST.nodes[e.from].title : 'task phrase'} <b>—[:${e.type}]→</b>`);
  $('#drawer-body').innerHTML = `<div class="d-kind">${kh[0]} · ${kh[1]}</div><h4>${n.title}</h4><div class="d-id">${n.id || '(:Term {name: "' + n.title + '"})'}</div>
    <div class="d-line">${d.line}</div><ul>${d.facts.map(f => `<li>${f}</li>`).join('')}</ul>
    <div class="d-edges">${[...inn, ...out].join('<br>')}</div>`;
  $('#drawer').classList.add('open');
  Object.values(trail.cards).forEach(c => c.classList.remove('sel')); trail.cards[key].classList.add('sel');
}
function closeDrawer() { $('#drawer').classList.remove('open'); Object.values(trail.cards).forEach(c => c.classList.remove('sel')); }

/* ---------- brief ---------- */
const brief = { strings: [] };
(function buildBrief() {
  const b = $('#brief-body');
  ST.brief.forEach(r => {
    let d;
    if (r.h) d = el('div', 'bh', `${r.h}<small>${r.sub}</small>`);
    else if (r.k) d = el('div', 'bk', `<b>${r.k}</b>: ${r.v}${r.ev ? `<i>${r.ev}</i>` : ''}`);
    else if (r.call) { d = el('div', 'bc'); d.textContent = 'Call: ' + r.call; }
    else { d = el('div', 'bc chk'); d.textContent = 'Check: ' + r.chk; }
    if (r.id) d.id = r.id;
    b.appendChild(d);
  });
  const c = $('#code-lines');
  ST.code.forEach(l => {
    const d = el('div', 'cl');
    const html = l.t.replace(/&/g, '&amp;').replace(/</g, '&lt;')
      .replace(/\b(fit_garch11|violations|conditional_coverage|genpareto\.fit|np\.sqrt)\b/g, '<span class="fn">$1</span>')
      .replace(/(strict=True|alpha=0\.01|floc=0|scale=100|mean='Zero')/g, '<span class="kw">$1</span>');
    d.innerHTML = html + (l.cm ? `<span class="cm">${l.cm}</span>` : '');
    d.dataset.from = l.from || '';
    c.appendChild(d);
  });
  const lad = $('#ladder');
  ST.ladder.forEach(r => lad.appendChild(el('div', 'rung ' + (r.c || ''), `<div class="k">${r.k}</div><div class="n">${r.n}</div><div class="d">${r.d}</div>`)));
})();
function briefCode() {
  const svg = $('#brief-strings'); svg.innerHTML = ''; brief.strings = [];
  $$('#code-lines .cl').forEach((d, i) => later(() => d.classList.add('show'), 200 + i * 110));
  later(() => {
    $$('#code-lines .cl').forEach((d, i) => {
      if (!d.dataset.from) return;
      const src = document.getElementById(d.dataset.from), a = rectOf(src), b = rectOf(d);
      const p = addString(svg, { x: a.x + a.w + 4, y: a.y + a.h / 2 }, { x: b.x - 2, y: b.y + b.h / 2 }, 'str thin', { sagK: 0.06, sagMin: 10 });
      p._draw(i * 160);
      later(() => { src.classList.add('lit'); d.classList.add('lit'); }, i * 160 + 400);
      if (d.dataset.from === 'b-cc') later(() => { $('#sc-brief').classList.add('focus'); d.classList.add('hero'); src.classList.add('hero'); const a = $('#b-alpha'); if (a) a.classList.add('hero'); }, 1500);
    });
  }, 900);
}
function briefReset() {
  $('#brief-strings').innerHTML = '';
  $$('#code-lines .cl').forEach(d => d.classList.remove('show', 'lit'));
  $$('#brief-body .lit').forEach(d => d.classList.remove('lit'));
  $$('#ladder .rung').forEach(d => d.classList.remove('show'));
  $('#sc-brief').classList.remove('focus'); $$('#sc-brief .hero').forEach(d => d.classList.remove('hero'));
}

/* ---------- close: a few decorative strings ---------- */
(function () {
  const svg = $('#close-strings'), R = rng(7);
  for (let i = 0; i < 9; i++) {
    const a = { x: R() * 1920, y: 40 + R() * 200 }, b = { x: R() * 1920, y: 820 + R() * 220 };
    const p = addString(svg, a, b, 'str thin', { sagK: 0.04 }); p.style.opacity = .5; (brief.close = brief.close || []).push(p);
  }
})();

/* =====================================================================
   SCENES — each step: cap (narration + caption), optional d (seconds), on()
   ===================================================================== */
function thud(delay = 0) { later(() => { if (instant) return; stage.classList.remove('thud'); void stage.offsetWidth; stage.classList.add('thud'); }, delay); }
const SCENES = [
  { id: 'cover', name: 'Case file', steps: [
    { cap: 'Every number in a risk report looks right. This one wasn’t.', d: 3.4 },
  ]},
  { id: 'crime', name: 'The crime', reset() { clearDots('#dots-promised'); clearDots('#dots-delivered'); clearDots('#dots-evt'); $$('#term-body span').forEach(s => s.classList.remove('on')); }, steps: [
    { cap: 'A risk desk asks: how bad can tomorrow get?', d: 3.05 },
    { cap: 'The answer is one number. Banks set their limits and their capital on it.', d: 4.0 },
    { cap: 'An AI agent writes the code. It runs clean.', d: 3.4, on() { $$('#term-body span').forEach((s, i) => later(() => s.classList.add('on'), 250 + i * 300)); } },
    { cap: 'No errors. No warnings. And the answer is wrong.', d: 3.55, on() { thud(1500); } },
    { cap: 'In 2012, a spreadsheet error understated one bank’s risk. The trades behind it lost six billion dollars.', d: 7.45, on() { thud(900); } },
  ]},
  { id: 'lineup', name: 'The lineup', reset() { $$('.suspect').forEach(s => s.classList.remove('guilty', 'spot')); }, steps: [
    { cap: 'Four traps in one task. Which line is lying?', d: 2.75 },
    { cap: 'Four traps in one task. Which line is lying?', d: 1.2, silent: true, on() { $$('.suspect').forEach((s, i) => { later(() => s.classList.add('spot'), i * 360); later(() => s.classList.remove('spot'), i * 360 + 340); }); } },
    { cap: 'Trick question. All four can. Each one runs. Each one bends the answer.', d: 5.35, on() { $$('.suspect').forEach((s, i) => { later(() => s.classList.add('guilty'), i * 420); thud(i * 420 + 60); }); } },
    { cap: 'And nothing tells the model it’s wrong.', d: 2.1 },
  ]},
  { id: 'board', name: 'The evidence board', reset() { wide.set('pile'); wide.paths.forEach(p => p._hide()); $('#cnt-nodes').textContent = '0'; $('#cnt-edges').textContent = '0'; $$('#wide-legend .chip.on').forEach(c => c.click()); }, steps: [
    { cap: 'Enter Lamuir, a coding agent for quant and risk teams: third of sixty-one at Agenthon, same score as first.', d: 7.1 },
    { cap: '', d: 0.5, silent: true },
    { cap: 'So we gave it an evidence board: Relate, Neo4j’s embedded graph. No server.', d: 5.2, on() { wide.set('board'); } },
    { cap: 'Every card pinned. Then string: requires, implemented by, validated by, on fail.', d: 6.15, on() { wide.paths.forEach((p, i) => p._draw(700 + i * 16)); } },
    { cap: 'Now every relationship is one Cypher query away.', d: 4.0,
      on() { wide.paths.forEach(p => p._draw(0)); countUp($('#cnt-nodes'), 369, 1600); countUp($('#cnt-edges'), 126, 2000); } },
  ]},
  { id: 'trail', name: 'Follow the string', reset: trailReset, steps: [
    { cap: '', d: 0.6, silent: true, on: () => trailStep(0, 0) },
    { cap: 'Follow one thread. The task names a statistical test, and the graph knows what it needs.', d: 5.5, on: () => { trailStep(1, 1); later(() => trailStep(2, 2), 1900); later(() => trailStep(3, 3), 3500); } },
    { cap: 'The config says 0.99. The function wants 0.01.', d: 4.15, on: () => trailStep(3, 6, 5) },
    { cap: 'Search finds what sounds alike. The graph follows what the method requires.', d: 4.35, on: () => trailStep(3, 6, 5) },
    { cap: '', d: 1.2, silent: true, on: () => { trailStep(4, 4); later(() => trailStep(5, 5), 500); } },
    { cap: 'And when a check fails? Plan B is already in the graph, one query away.', d: 4.95, on: () => trailStep(6, 5),
      web: { cap: 'And when a check fails? Plan B is already on the board. That query just ran, live, in this browser tab.', d: 7.4, clip: 'w20', on: () => { trailStep(6, 5); liveAsk(); } } },
    { cap: '', d: 2.8, silent: true, on: () => { trailStep(6, 5); liveNow(); }, web: { d: 0.4 } },
  ]},
  { id: 'brief', name: 'The briefing', reset: briefReset, steps: [
    { cap: 'Before it writes a line, the agent gets a one-page briefing from the graph.', d: 4.0 },
    { cap: 'The briefing says one percent. So does the code.', d: 3.7, on: briefCode },
    { cap: 'Get it backwards, and the safety check tests the wrong thing. It still returns a number. And a bank’s risk limit rests on it.', d: 7.9, on() { $$('#ladder .rung').forEach((r, i) => later(() => r.classList.add('show'), 150 + i * 1000)); } },
  ]},
  { id: 'verdict', name: 'The verdict', steps: [
    { cap: 'The result on this task. Before the graph, it passed 57 percent of its runs.', d: 5.2 },
    { cap: 'With the graph: 100 percent.', d: 2.6 },
    { cap: 'Case closed.', d: 1.4, on() { thud(140); } },
  ]},
  { id: 'close', name: 'Models guess. Graphs know.', steps: [
    { cap: 'The graph doesn’t answer the case. It briefs the agent.', d: 3.2, on() { (brief.close || []).forEach((p, i) => p._draw(i * 150)); } },
    { cap: 'Lamuir and Relate. Every number looks right. Take the demo for a test drive, and check for yourself.', d: 5.8,
      web: { cap: 'Lamuir and Relate. Every number looks right. Now you can check.', d: 4.3, clip: 'w29' } },
  ]},
];
if (!VIDEO) SCENES.forEach(sc => sc.steps.forEach(st => { if (st.web) Object.assign(st, st.web); }));
SCENES.forEach(s => { s.el = $('#sc-' + s.id); s.steps.forEach(st => { if (!st.d) st.d = Math.max(2.4, +(st.cap.split(/\s+/).length / 3.0 + 0.7).toFixed(1)); }); });
const idx = id => SCENES.findIndex(s => s.id === id);
const TOTAL = SCENES.reduce((a, s) => a + s.steps.reduce((b, st) => b + st.d, 0), 0);
window.CASEFILE = { SCENES, TOTAL, VIDEO };
{ const u = Q.get('url'); if (u && $('#demo-url')) $('#demo-url').textContent = u.replace(/^https?:\/\//, ''); }

/* ---------- engine ---------- */
const state = { mode: 'idle', playing: false, voice: Q.get('voice') === '1', captions: Q.get('cap') !== '0' };
const cur = { si: -1, st: -1 };
let autoTimer = null, stepDone = false, speechDone = true;

function applyStep(scene, k, inst) {
  instant = inst;
  scene.el.classList.add('st-' + k);
  const s = scene.steps[k]; if (s.on) s.on();
  instant = false;
}
function resetScene(scene) {
  killTimers();
  [...scene.el.classList].filter(c => c.startsWith('st-')).forEach(c => scene.el.classList.remove(c));
  instant = true; if (scene.reset) scene.reset(); instant = false;
}
function go(si, st, opts = {}) {
  si = Math.max(0, Math.min(SCENES.length - 1, si));
  const scene = SCENES[si]; st = Math.max(0, Math.min(scene.steps.length - 1, st));
  clearTimeout(autoTimer);
  if (si === cur.si && st === cur.st + 1) {
    applyStep(scene, st, false);
  } else {
    stage.classList.add('instant');
    if (si !== cur.si) { SCENES.forEach(s => s.el.classList.remove('active')); }
    resetScene(scene);
    void stage.offsetWidth;
    scene.el.classList.add('active');
    for (let k = 0; k < st; k++) applyStep(scene, k, true);
    void stage.offsetWidth;
    stage.classList.remove('instant');
    // let the scene fade in, then play the target step with motion
    if (opts.instant) { stage.classList.add('instant'); applyStep(scene, st, true); void stage.offsetWidth; stage.classList.remove('instant'); }
    else requestAnimationFrame(() => requestAnimationFrame(() => applyStep(scene, st, false)));
  }
  cur.si = si; cur.st = st;
  const step = scene.steps[st];
  setCaption(step.cap);
  updateHud();
  if (state.playing) schedule(step);
}
function setCaption(t) {
  const c = $('#caption-text');
  if (c.textContent === t) { c.classList.toggle('on', !!t); return; }
  c.classList.remove('on');
  setTimeout(() => { c.textContent = t; c.classList.toggle('on', !!t); }, 180);
}
function elapsedBefore(si, st) { let t = 0; for (let i = 0; i < SCENES.length; i++) for (let k = 0; k < SCENES[i].steps.length; k++) { if (i > si || (i === si && k >= st)) return t; t += SCENES[i].steps[k].d; } return t; }
function updateHud() {
  if (cur.si < 0) return; // nothing is on stage yet (the voice manifest can arrive before the first scene)
  $('#progress-fill').style.width = (100 * (elapsedBefore(cur.si, cur.st) + SCENES[cur.si].steps[cur.st].d) / TOTAL) + '%';
  $('#btn-toggle').textContent = state.playing ? '❚❚' : '▶';
  $('#btn-voice').textContent = state.voice ? '🔊' : '🔇';
  $$('#chapters button').forEach((b, i) => b.classList.toggle('on', i === cur.si));
}
function atEnd() { return cur.si === SCENES.length - 1 && cur.st === SCENES[cur.si].steps.length - 1; }
function next() { const sc = SCENES[cur.si]; if (cur.st < sc.steps.length - 1) go(cur.si, cur.st + 1); else if (cur.si < SCENES.length - 1) go(cur.si + 1, 0); else finish(); }
function prev() { if (cur.st > 0) go(cur.si, cur.st - 1, { instant: true }); else if (cur.si > 0) go(cur.si - 1, SCENES[cur.si - 1].steps.length - 1, { instant: true }); }
function schedule(step) {
  window.__cue = cueIndex(cur.si, cur.st);
  stepDone = false; speechDone = true;
  const clip = state.voice && clips && (step.clip ? clipsById[step.clip] : clips[cueIndex(cur.si, cur.st)]);
  if (clip) { speechDone = false; playClip(clip, () => { speechDone = true; if (stepDone) advance(); }); }
  autoTimer = setTimeout(() => { stepDone = true; if (speechDone) advance(); }, step.d * 1000 / speed);
}
function advance() { if (!state.playing) return; if (atEnd()) finish(); else next(); }
function finish() { state.playing = false; setMode('explore'); updateHud(); }
function setMode(m) { state.mode = m; stage.classList.remove('mode-idle', 'mode-auto', 'mode-explore'); stage.classList.add('mode-' + m); }
function play(from) { setMode('auto'); state.playing = true; if (from) go(from[0], from[1]); else schedule(SCENES[cur.si].steps[cur.st]); updateHud(); }
function pause() { state.playing = false; clearTimeout(autoTimer); stopClip(); setMode('explore'); updateHud(); }

/* ---------- Relate, live in the tab (relate-explorer module: Relate WASM on the same graph) ---------- */
const live = { rx: null, graph: null, scene: null, explorer: null, raf: 0, failed: false };
const liveReady = (location.protocol === 'file:' ? Promise.reject(new Error('file')) : import('./relate-explorer/relate-explorer.js').then(async rx => {
  live.rx = rx; live.graph = await rx.openRelate();
  live.scene = rx.mountAskScene($('#live-ask'), live.graph, { theme: 'paper', startAt: 0, featured: /not a probability/,
    kicker: 'Relate WASM · an in-memory copy of the same graph', question: 'A check failed. Where do I go next?' });
  stage.classList.add('relate-on');
})).catch(e => { live.failed = true; stage.classList.add('relate-off'); });
window.__relate = liveReady;
setTimeout(() => { if (!live.graph && !live.failed) stage.classList.add('relate-slow'); }, 20000);
function liveHide() { cancelAnimationFrame(live.raf); $('#live-panel').classList.remove('show'); }
function liveAsk() {
  const panel = $('#live-panel'); cancelAnimationFrame(live.raf);
  if (instant) { panel.classList.add('show'); liveReady.then(() => { if (live.scene && panel.classList.contains('show')) live.scene.seek(99); }); return; }
  if (live.scene) live.scene.seek(0);
  later(() => {
    panel.classList.add('show');
    const t0 = performance.now();
    const tick = () => { const t = 2.3 + (performance.now() - t0) / 1000 * speed * 1.35; if (live.scene) live.scene.seek(t); if (t < 9 && panel.classList.contains('show')) live.raf = requestAnimationFrame(tick); };
    tick();
  }, 2700);
}
function liveNow() {
  const panel = $('#live-panel'); if (panel.classList.contains('show')) return;
  cancelAnimationFrame(live.raf); panel.classList.add('show');
  if (instant) { liveReady.then(() => { if (live.scene && panel.classList.contains('show')) live.scene.seek(99); }); return; }
  const t0 = performance.now();
  const tick = () => { const t = 2.6 + (performance.now() - t0) / 1000 * speed * 1.6; if (live.scene) live.scene.seek(t); if (t < 9 && panel.classList.contains('show')) live.raf = requestAnimationFrame(tick); };
  tick();
}
function openExplorer() {
  if (state.playing) pause();
  $('#explorer-overlay').classList.add('show'); stage.classList.add('explorer-open');
  liveReady.then(() => { if (live.graph && !live.explorer) live.explorer = live.rx.mountExplorer($('#explorer-mount'), live.graph, { theme: 'paper', title: 'Interrogate the graph' }); });
}
function closeExplorer() { $('#explorer-overlay').classList.remove('show'); stage.classList.remove('explorer-open'); }

/* ---------- voice clips (optional): voice/manifest.json + one mp3 per cue, ids c00, c01, … ---------- */
let clips = null, clipAudio = null; const clipsById = {};
function cueIndex(si, st) { let n = 0; for (let i = 0; i < si; i++) n += SCENES[i].steps.length; return n + st; }
/* Narration plays through ONE Web Audio context for the whole film: every clip is fetched and decoded up front and
   played as a buffer on the same output stream. A new <audio> element per cue opens and closes an output stream at
   every step, which is what glitched in Firefox. The render harness (?hold=1) keeps the plain <audio> path. */
const AC = window.AudioContext || window.webkitAudioContext;
const useWebAudio = !!AC && Q.get('hold') !== '1' && Q.get('audio') !== 'element';
let actx = null, clipNode = null, clipSeq = 0;
function audioCtx() { if (!actx && useWebAudio) { try { actx = new AC({ latencyHint: 'playback' }); } catch (e) { try { actx = new AC(); } catch (e2) { actx = null; } } } return actx; }
window.__audio = () => ({ path: useWebAudio ? 'webaudio' : 'element', ctx: actx && actx.state, rate: actx && actx.sampleRate, playing: !!clipNode, element: !!clipAudio });
function unlockAudio() { const c = audioCtx(); if (c && c.state === 'suspended') c.resume().catch(() => {}); }
['pointerdown', 'keydown', 'touchend'].forEach(ev => addEventListener(ev, unlockAudio, { capture: true, passive: true }));
function loadClip(c) {
  if (!c._buf) c._buf = fetch('voice/' + c.file).then(r => { if (!r.ok) throw new Error('clip ' + r.status); return r.arrayBuffer(); })
    .then(ab => new Promise((res, rej) => { const p = audioCtx().decodeAudioData(ab, res, rej); if (p && p.catch) p.catch(rej); }));
  return c._buf;
}
function stopClip() {
  clipSeq++;
  if (clipNode) { const { src, gain } = clipNode; clipNode = null; src.onended = null;
    try { const t = actx.currentTime; gain.gain.setValueAtTime(gain.gain.value, t); gain.gain.linearRampToValueAtTime(0, t + 0.04); src.stop(t + 0.05); } catch (e) {} }
  if (clipAudio) { clipAudio.onended = null; clipAudio.onerror = null; clipAudio.pause(); clipAudio = null; }
}
function playElement(c, fin) {
  clipAudio = new Audio('voice/' + c.file); if (speed !== 1) clipAudio.playbackRate = speed;
  clipAudio.onended = fin; clipAudio.onerror = fin;
  const pr = clipAudio.play(); if (pr && pr.catch) pr.catch(e => { if (e && e.name === 'NotAllowedError' && Q.get('hold') !== '1') soundGate(); else fin(); });
}
function playClip(c, done) {
  stopClip();
  const seq = clipSeq; let fired = false; const fin = () => { if (!fired && seq === clipSeq) { fired = true; done(); } };
  const ctx = audioCtx();
  if (!ctx) { playElement(c, fin); return; }
  const start = buf => {
    if (seq !== clipSeq) return;
    const src = ctx.createBufferSource(), gain = ctx.createGain();
    src.buffer = buf; if (speed !== 1) src.playbackRate.value = speed;
    src.connect(gain); gain.connect(ctx.destination);
    src.onended = () => { if (clipNode && clipNode.src === src) clipNode = null; fin(); };
    clipNode = { src, gain }; src.start(ctx.currentTime + 0.03);
  };
  const ready = ctx.state === 'running' ? Promise.resolve() : Promise.race([ctx.resume().catch(() => {}), new Promise(r => setTimeout(r, 500))]);
  Promise.all([loadClip(c), ready]).then(([buf]) => {
    if (seq !== clipSeq) return;
    if (ctx.state !== 'running') { soundGate(); return; }   // blocked until the first click
    start(buf);
  }).catch(() => { if (seq === clipSeq) playElement(c, fin); });
}
/* browsers block audio until the first click: stop, and offer one clear button instead of playing silently */
function soundGate() {
  if ($('#sound-gate')) return;
  pause(); go(0, 0, { instant: true }); setMode('idle');
  const g = el('div', '', '<button class="sg-go">▶ Play with sound</button><button class="sg-mute">or watch silently, with captions</button>'); g.id = 'sound-gate';
  stage.appendChild(g);
  $('.sg-go', g).onclick = () => { unlockAudio(); g.remove(); play([0, 0]); };
  $('.sg-mute', g).onclick = () => { g.remove(); state.voice = false; play([0, 0]); };
}
let clipsReady = Promise.resolve();
if (Q.get('voice') !== '0') {
  clipsReady = fetch('voice/manifest.json').then(r => r.json()).then(m => {
    clips = {}; (m.clips || []).forEach(c => { clipsById[c.id] = c; const k = /^c(\d+)$/.exec(c.id); if (k) clips[+k[1]] = c; }); state.voice = true; try { updateHud(); } catch (e) {}
    if (audioCtx()) Object.values(clips).forEach(c => loadClip(c).catch(() => { c._buf = null; }));
  }).catch(() => { clips = null; });
}

/* ---------- controls ---------- */
const chap = $('#controls');
const chWrap = el('span', 'chs'); chWrap.id = 'chapters'; chWrap.style.cssText = 'position:static;display:flex;gap:2px';
SCENES.forEach((s, i) => { const b = el('button', '', String(i + 1)); b.title = s.name; b.style.cssText = 'width:30px;font-size:14px;font-family:JBMono,monospace'; b.addEventListener('click', e => { e.stopPropagation(); const was = state.playing; if (!was) setMode('explore'); go(i, was ? 0 : SCENES[i].steps.length - 1, { instant: !was }); }); chWrap.appendChild(b); });
chap.insertBefore(chWrap, $('#btn-voice')); chap.insertBefore(el('span', 'sep'), $('#btn-voice'));
const css = el('style'); css.textContent = '#chapters button.on{background:var(--red)}'; document.head.appendChild(css);

const acts = {
  play() { play([1, 0]); },
  explore() { setMode('explore'); go(1, 0); },
  replay() { play([0, 0]); },
  'goto-board'() { setMode('explore'); go(idx('board'), 4, { instant: true }); },
  prev() { if (state.playing) pause(); prev(); },
  next() { if (state.playing) pause(); next(); },
  toggle() { if (state.playing) pause(); else if (atEnd()) play([0, 0]); else play(); },
  voice() { state.voice = !state.voice; if (!state.voice) stopClip(); updateHud(); },
  captions() { state.captions = !state.captions; stage.classList.toggle('nocap', !state.captions); },
  home() { pause(); setMode('idle'); go(0, 0, { instant: true }); },
  'close-drawer'() { closeDrawer(); },
  explorer() { openExplorer(); },
  'close-explorer'() { closeExplorer(); },
};
document.addEventListener('click', e => { const b = e.target.closest('[data-act]'); if (b && acts[b.dataset.act]) { e.preventDefault(); acts[b.dataset.act](); } });
addEventListener('keydown', e => {
  if ($('#explorer-overlay').classList.contains('show')) { if (e.key === 'Escape') closeExplorer(); return; }
  if (e.key === ' ') { e.preventDefault(); state.mode === 'idle' ? acts.play() : acts.toggle(); }
  else if (e.key === 'ArrowRight' || e.key === 'PageDown') { state.mode === 'idle' ? acts.explore() : acts.next(); }
  else if (e.key === 'ArrowLeft' || e.key === 'PageUp') acts.prev();
  else if (e.key === 'v' || e.key === 'V') acts.voice();
  else if (e.key === 'c' || e.key === 'C') acts.captions();
  else if (e.key === 'h' || e.key === 'H') stage.classList.toggle('nohud');
  else if (e.key === 'Escape') closeDrawer();
  else if (e.key === 'Home') acts.home();
});
if (Q.get('hud') === '0') stage.classList.add('nohud');
if (!state.captions) stage.classList.add('nocap');

/* ---------- boot ---------- */
function boot() {
  const s = Q.get('s');
  if (Q.get('view') === 'explorer') { setMode('idle'); go(0, 0, { instant: true }); openExplorer(); return; }
  if (s && idx(s) >= 0) { setMode('explore'); const sc = SCENES[idx(s)]; go(idx(s), Q.has('st') ? +Q.get('st') : sc.steps.length - 1, { instant: true }); }
  else if (Q.get('auto') === '1') { go(0, 0, { instant: true }); if (Q.get('hold') === '1') window.__go = () => play([0, 0]); else clipsReady.then(() => setTimeout(() => play([0, 0]), 400)); }
  else { setMode('idle'); go(0, 0); }
}
(document.fonts && document.fonts.ready ? document.fonts.ready : Promise.resolve()).then(boot);
})();

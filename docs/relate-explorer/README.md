# relate-explorer

A drop-in module that puts the Lamuir knowledge graph, live, into any page. It loads the exported graph
(369 nodes, 126 relationships) into Relate compiled to WebAssembly and gives you:

1. **`mountExplorer`**: a Cypher box with seven one-click questions. Visitors can edit the query and run their own.
2. **`mountAskScene`**: an 8-second scene, "A check failed. Where do I go next?", that types a
   `VALIDATED_BY` then `ON_FAIL` query and shows its six rows. The rows are computed by Relate when the scene
   mounts. Nothing in the scene is pre-baked.
3. **`openRelate`**: the database itself, as `run(cypher, params)`, if you want your own UI.

No framework, no build step, no network requests outside this folder.

```
relate-explorer/
  relate-explorer.js     the module (ES module, about 222 lines)
  relate-explorer.css    styles, all scoped under .rx
  data/graph.json        the graph export (260 KB)
  data/precomputed.json  saved answers for the one-click questions, shown only if Relate fails to load
  vendor/relate/         @relate/relate-wasm 1.5.0 (Apache 2.0), 7.3 MB of WebAssembly
  index.html             standalone page: scene on top, explorer below
  examples/embed.html    the module inside a fixed-size stage scaled with a CSS transform, in the paper theme
```

## Try it

WebAssembly and ES modules do not load from `file://`, so serve the folder:

```
cd docs/relate-explorer && python3 -m http.server 8778
```

| URL | What you get |
|---|---|
| `http://localhost:8778/` | scene and explorer on one page |
| `http://localhost:8778/?view=scene` | the scene alone, filling the window (use this at 1620×1080 or 1350×900 for 3:2) |
| `http://localhost:8778/?view=scene&play` | the same, playing from the start |
| `http://localhost:8778/?view=explorer` | the explorer alone |
| add `&theme=paper` | the light case-file theme |
| `http://localhost:8778/examples/embed.html` | embedded in a scaled stage from a classic script |

## Embed it

Copy the whole folder next to your page. Keep its layout, because the module finds the data and the WASM relative
to its own URL.

```html
<link rel="stylesheet" href="relate-explorer/relate-explorer.css">
<div id="ask"></div>
<div id="explorer"></div>

<script>
  // Works from a classic script. No type="module" needed on the host page.
  import('./relate-explorer/relate-explorer.js').then(async (rx) => {
    const graph = await rx.openRelate();                       // about 0.4 s, once per page
    const scene = rx.mountAskScene(document.getElementById('ask'), graph, { theme: 'paper' });
    rx.mountExplorer(document.getElementById('explorer'), graph, { theme: 'paper', title: 'Interrogate the graph' });
    scene.play();                                              // or scene.seek(t) from your own timeline
  });
</script>
```

Open the graph once and pass the same `graph` object to both mounts.

### Loading and fallback

Both mount functions also take the **promise** from `openRelate()`, so you can mount before Relate has loaded:

```js
const opening = rx.openRelate();                       // no await
const scene = rx.mountAskScene(askEl, opening, { theme: 'paper' });
rx.mountExplorer(explorerEl, opening, { theme: 'paper' });
```

- While the promise is pending, each element shows "Loading Relate…".
- If Relate has not loaded after `timeout` milliseconds (default 20000), or fails to start, the element shows
  answers saved from the same queries (`data/precomputed.json`) and says so: the scene's kicker and the meta lines
  read "saved answer" and never "computed in this tab". Only the one-click questions have saved answers.
- If Relate arrives after the timeout, the element switches to the live graph by itself.
- The handle works straight away (`seek`, `play`, `ask`, `run` wait or do nothing until something is mounted) and
  adds `handle.ready` (the promise) and `handle.live` (true once the live graph is showing). Check `handle.live`
  before recording, so a film never captures saved answers by accident.
- Passing an already-loaded `graph`, as in the first example, behaves exactly as before.
- The standalone `index.html` mounts this way, with the 20-second fallback. Its hints depend on context: opened from disk it says to serve the folder over http, and on a web host it says Relate could not start and that the answers shown are saved ones.

Regenerate `data/precomputed.json` if you change the graph or the questions; its keys are the exact query strings.

### The scene on a timeline

`mountAskScene` returns `{ duration, result, seek(t), play(), stop(), destroy() }`.

- The scene is a pure function of time. `seek(t)` with `t` in seconds renders that moment exactly, so a
  seek-driven film can call `scene.seek(t - sceneStart)` every frame, and frame capture is deterministic.
- `play()` reruns the query, then animates in real time and resolves when the scene ends.
- After mounting, the scene rests on its final frame. Pass `{ startAt: 0 }` to start blank.

Beats, in seconds: kicker 0.1, question 0.4, query typed 1.3 to 2.9, rows 3.1 to 5.0, "check units" row
highlighted 5.4, footer 5.6. Hold to 8.

Options: `kicker`, `question`, `cypher`, `duration`, `columns` (three header labels), `featured` (a regex that picks
the row to highlight, default `/check units/`), `theme`, `startAt`. A custom `cypher` should return three columns:
the check, what it reports, where to go.

### Size and 3:2

- **The scene scales with the width of its mount element** (container query units), so it works in a 1620×1080
  frame, a 1350×900 frame, or a fixed stage scaled with `transform: scale()`. Give the mount element a width and,
  if you want the scene vertically centred, a height. It looks right from about 800 px wide.
- **The explorer scales with `font-size`.** Set it on the mount element (16 px on a normal page, about 21 px inside
  a 1620-wide stage).

### Theme

Two themes ship: the default dark one, and `theme: 'paper'` (ink on paper, red accent). Everything else is CSS
custom properties on the mount element:

```css
#ask { --rx-accent: #a31f1b; --rx-accent2: #d2322c; --rx-sans: Playfair, serif; --rx-mono: JBMono, monospace; }
```

`--rx-fg`, `--rx-dim`, `--rx-panel`, `--rx-line`, `--rx-accent`, `--rx-accent2`, `--rx-on-accent`, `--rx-ok`,
`--rx-warn`, `--rx-code`, `--rx-kw`, `--rx-label`, `--rx-param`, `--rx-chip`, `--rx-th-bg` (set this one to the
colour behind the results table), `--rx-sans`, `--rx-mono`. The scene's headline and footer have no background of
their own, so in the paper theme put the scene on a light surface.

### Your own queries

```js
const { rows, ms } = graph.run('MATCH (m:Method)-[:TAGGED]->(t:Term) RETURN m.package_label, t.name');
```

`run` throws an `Error` with Relate's message on a bad query. After loading, the graph is read-only: `run` refuses queries that write (`CREATE`, `MERGE`, `SET`, `DELETE`, `REMOVE`, `DROP`, `LOAD CSV`, `CALL`, `FOREACH`), so a visitor cannot change or empty it. Pass `openRelate({ readOnly: false })` to turn that off. The explorer shows the first 60 rows and says so ("showing 60 of 115 rows"); change it with `mountExplorer(el, graph, { limit })`. `rx.QUESTIONS` is the list of one-click questions
(`{ask, cypher}`); pass your own list as `mountExplorer(el, graph, { questions })`. `rx.ASK_CYPHER` is the scene's
query, `rx.highlight(cypher)` is the syntax colouring, `rx.tableHtml(rows)` renders rows. List values (arrays, and plain `a|b|c` alternations such as `ON_FAIL.match`) are shown as separate chips.

## What is in the graph

| Label | Count | | Relationship | Count |
|---|---|---|---|---|
| Method | 115 | | REQUIRES | 71 |
| Task | 86 | | TAGGED | 27 |
| APIRef | 85 | | REQUIRES_PARAMETER | 11 |
| Snippet | 39 | | IMPLEMENTED_BY | 7 |
| Term | 27 | | ON_FAIL | 6 |
| Concept | 16 | | VALIDATED_BY | 3 |
| Meta | 1 | | REPLACES | 1 |

Useful properties: `label` (the card's full title, or a short hand-written name on the 8 nodes the wired relationships touch), `title`, `Method.package_label` (set on the 5 wired method packages), `Term.name`, `Snippet.name`,
`REQUIRES.provides` and `.when`, `REQUIRES_PARAMETER.param` and `.why`, `IMPLEMENTED_BY.call`,
`ON_FAIL.match` and `.action`. Corpus hash `8ff45d053dc034fb`, agent version v20114.

## What you can truthfully say about it

- **"The same graph", not "the same store".** The agent reads `store/router-v20114.db` on disk with the Python
  package `relate-db` 1.2.0 in Directory mode. The browser runs Relate WASM 1.5.0 on an in-memory copy of that
  graph, loaded from `data/graph.json`.
- **"Computed in this tab" and "no server" are literal.** The page makes no request other than loading its own files.
- **Timings are measured per run** with `performance.now()` and shown as "under 1 ms" below one millisecond. The
  scene runs its query once to warm up and shows the timing of the next run. Quote "under 1 ms" or "a few
  milliseconds", not a specific figure.
- **17 of 115 methods are wired** into 5 method packages so far, which is why `ON_FAIL` has 6 rows and
  `VALIDATED_BY` has 3. The scene shows all six.

## Tested

Headless Chrome, 2026-12-09: all seven questions return rows (6, 3, 2, 4, 7, 5, 7), a bad query shows Relate's
parse error, write queries are refused and the node count stays 369, the loading state, the timeout fallback, a late arrival and a
failed start all behave as described, the scene renders at 1620×1080, 1350×900 and inside a 1620×1080 stage scaled down to 900×600, and
there are no console errors. The graph loads in about 0.4 s. Not tested in Safari or Firefox.

The two-hop and plan-B questions build on queries from the race version of the demo (`LIVEQ_REQ`, `LIVEQ_PLANB`).

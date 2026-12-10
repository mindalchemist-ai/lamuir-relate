# Case File B — "The Number That Looked Right"

An interactive detective story about Lamuir × Relate. An AI agent writes risk code that runs clean and is quietly
wrong; Lamuir goes in briefed, because Relate turned its 216 knowledge cards into an evidence board.

**The story in four sentences.** A bank's risk number is one number, and limits and capital rest on it. An AI agent
can write the code for it, run without a single error, and still be wrong. Lamuir keeps what a specialist knows as a
graph in Relate, so before it writes a line it gets a one-page briefing: for this task, that the safety check takes
the chance of a breach (0.01) and not the confidence level (0.99). The film follows that one fact from the graph to
the line of code it shaped, then shows the record on the task: 4 of 7 runs passed before the graph (57%), 6 of 6
with it (100%). These are every run on record, not a controlled on/off test; agent versions before and with the
graph differ in more than the graph.

**What connects to what.** The graph lives in one Relate store (`relate-db 1.2.0`, Directory mode, no server):
369 nodes and 126 relationships. The 216 knowledge cards are the 115 Method, 16 Concept and 85 APIRef nodes; the
other 153 nodes are 39 Snippet, 27 Term, 86 Task and 1 Meta.

```
(:Term)<-[:TAGGED]-(:Method)-[:REQUIRES]->(:Method)          words in a task find methods; methods name what they depend on
(:Method)-[:REQUIRES_PARAMETER]->(:Concept)                  the convention questions an expert would ask
(:Method)-[:IMPLEMENTED_BY]->(:Snippet)                      tested code
(:Method)-[:VALIDATED_BY]->(:Snippet)-[:ON_FAIL]->(...)      a check, and what to do when it fails
```

For each task the router runs these as Cypher, seals the rows into one brief, and the agent writes code from it.

Plain HTML, CSS and JavaScript. No build step, no network, fonts vendored. **Relate itself runs in the page**: the
same graph, loaded into Relate WASM, answers the film's plan-B query and every query you type into the evidence board.

## Run it

```bash
cd docs
python3 -m http.server 5172      # then open http://localhost:5172
```

Opening `index.html` straight from disk plays the story, but WebAssembly does not load from `file://`, so the live
Relate parts need the local server above.

## Three ways in

- **Play the case**: autoplay with narration and captions. The interactive page has its own closing lines and its
  live-query line ("That query just ran, live, in this browser tab").
- **The video cut**: `index.html?cut=video` plays the narration of the submission video, 1:56: no browser lines,
  and a closing call to action. `&url=<demo address>` puts the demo link on the end card.
- **Investigate it yourself**: step with the arrow keys, click the suspects, click any card on the close-up board
  to read the real evidence, hover the 369 pins on the wide board, filter by node type.

- **Open the evidence board**: live Cypher on Relate WASM (369 nodes, 126 relationships). Seven one-click
  questions, or edit the query and run your own. Direct link: `index.html?view=explorer`.

| Key | Action |
|---|---|
| Space | play / pause |
| ← → | previous / next beat |
| V | narration on / off |
| C | captions on / off |
| H | hide the controls (clean frame for recording) |
| Home | back to the cover |

## Recording the video

The submission video is rendered, not screen-recorded: see "3:2 and the video" below. For a quick manual take, open
`index.html?auto=1&hud=0&ar=32` in a 1920×1280 window (add `&cap=0` for no captions) and screen-record. Jump straight to a scene with `?s=trail&st=3` (scenes: cover, crime, lineup, board, trail, brief, verdict, close).

## Where the content comes from

`data/graph.js` is the real graph of the submission version (369 nodes; from `docs/trace/data/graph.json` and
`graph_packages.json`). `data/story.js` holds the one route the story follows, `evt-pot-var` in run
`full-v20114-20261208`: its cards, parameters, quoted task sentences, Cypher, code and run evidence.
Sources for every figure are listed in [EVIDENCE.md](EVIDENCE.md).

Fonts: Playfair Display, Inter, JetBrains Mono, Caveat (SIL OFL 1.1) and Special Elite (Apache 2.0).

## Check the numbers yourself

The counts on the close-up board and the terminal on the evidence board come from real Cypher on the committed
Relate store. From the repository root:

```
pip install -r requirements.txt
python3 demo/verify_queries.py store/router-v20114.db
```

Output on our machine (timings vary by machine; every query stays in the low milliseconds or below):

```
count nodes                   1 rows   median 0.21 ms
count relationships           1 rows   median 0.12 ms
nodes 369 relationships 126
TAGGED                        3 rows   median 0.40 ms
REQUIRES*1..2                 2 rows   median 0.34 ms
REQUIRES_PARAMETER            4 rows   median 1.29 ms
IMPLEMENTED_BY                2 rows   median 0.28 ms
VALIDATED_BY                  1 rows   median 0.17 ms
ON_FAIL                       3 rows   median 1.24 ms
REQUIRES_PARAMETER            3 rows   median 1.23 ms
IMPLEMENTED_BY                0 rows   median 0.24 ms
VALIDATED_BY                  0 rows   median 0.14 ms
REQUIRES_PARAMETER            2 rows   median 1.14 ms
IMPLEMENTED_BY                2 rows   median 0.26 ms
VALIDATED_BY                  1 rows   median 0.20 ms
ON_FAIL                       2 rows   median 1.19 ms
{'params': 9, 'functions': 4, 'checks': 2, 'fallbacks': 5}
two hops from 'Kupiec'        2 rows   median 0.49 ms
   alpha | The tail probability the coverage test is run at (0.01 for a 99% VaR).
   strict | violations(...) needs strict=True (loss > VaR) or strict=False (loss >= VaR).
```

The last two rows are the ones on screen in the story: the tail probability (`alpha`) and the strict-or-not
comparison (`strict`), found two relationships away from the word "Kupiec" in the task.

## Relate in the browser

`relate-explorer/` is the shared module that loads the graph export (`relate-explorer/data/graph.json`) into
`@relate/relate-wasm` 1.5.0 (Apache 2.0, vendored) and provides the Cypher box and the "a check failed, where do I
go next?" scene used at 1:22 in the film. The rows in that scene are computed in the tab when the page loads;
nothing is pre-baked. It is the same graph the agent reads, not the same store: the agent reads
`store/router-v20114.db` on disk with `relate-db` 1.2.0 in Directory mode, the browser holds an in-memory copy.

## Voice

All narration clips are fetched and decoded when the page loads and play through one Web Audio context, so the
browser keeps a single audio output open for the whole film (a new `<audio>` element per cue glitched in Firefox).
There is no browser text-to-speech fallback: without the clips the film plays silently with captions. `?audio=element`
forces the plain `<audio>` path.

Recorded narration plays by default: `voice/manifest.json` lists one mp3 per cue of the video cut (ids `c00` to `c29`, matching
`data/cues.json`), plus `w20` and `w29`, the two lines only the interactive page speaks;, each clip starts on its cue, and the step holds until the clip ends. Add `?voice=0` for a silent
run with captions. Browsers block sound until the first click, so press Play rather than relying on `?auto=1` unless
the recorder allows autoplay.

## 3:2 and the video

`index.html?ar=32` shows the demo in a 3:2 frame (1920×1280) with captions in a band below the picture.
`media/case-file-b.srt`
is the caption file that matches the rendered video. `media/cover-3x2.jpg` is the cover image.

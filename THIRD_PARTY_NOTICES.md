# Third-party notices

The MIT license in `LICENSE` covers the Lamuir team's own work. The material listed below keeps its own license,
including the non-commercial CC BY-NC 4.0 benchmark excerpts.

Material in this repository that the Lamuir team did not write, and what the code depends on.

## Included in the repository

| What | Where | Source and license |
|---|---|---|
| Library documentation quoted in the `api_*` knowledge cards (45 cards) | `bench/versions/v20114/qfref/qfref/entries/api_*.md`, and the same card text inside `bench/versions/v20114/qfref/rag_index_v1.json`, `store/router-v20114.db/`, `docs/trace/data/graph.json`, `docs/relate-explorer/data/graph.json` and `docs/data/graph.js` | docstrings of [arch](https://github.com/bashtage/arch) (University of Illinois/NCSA Open Source License, `LICENSES/arch-NCSA.md`), [NumPy](https://github.com/numpy/numpy), [pandas](https://github.com/pandas-dev/pandas) and [SciPy](https://github.com/scipy/scipy) (each BSD 3-Clause, `LICENSES/*-BSD-3-Clause.txt`). Quoted for reference; copyright stays with those projects |
| Relate WebAssembly build, used by the story demo's live explorer and by the trace viewer (one shared copy) | `docs/relate-explorer/vendor/relate/` | Relate by Neo4j, npm package `@relate/relate-wasm` 1.5.0, vendored unchanged; Apache License 2.0 (`docs/relate-explorer/vendor/relate/LICENSE-APACHE-2.0`, `NOTICE.md`) |
| Sentences quoted from benchmark task statements, and short excerpts of task data printed by the agent in its recorded run cells | `eval/router/routes/*.json`, `eval/router/results.json`, `docs/trace/data/graph.json`, `docs/relate-explorer/data/graph.json`, `docs/data/story.js`, `docs/data/graph.js` | [QuantitativeFinance-Bench](https://github.com/QF-Bench/QuantitativeFinance-Bench), Creative Commons Attribution-NonCommercial 4.0 International. The tasks themselves are not included; running the benchmark needs your own checkout |
| Fonts of the story demo | `docs/assets/fonts/` | Playfair Display, Inter, JetBrains Mono, Caveat: SIL Open Font License 1.1 (`docs/assets/fonts/OFL.txt`, with each copyright line); Special Elite: Apache License 2.0 (`docs/assets/fonts/LICENSE-APACHE-2.0`). Unmodified |

## Generated, not third-party

- The narration in `docs/voice/` is synthesized speech: the team's script, generated locally with Qwen3-TTS
  (Qwen3-TTS 1.7B CustomVoice, voice "Aiden"; Apache License 2.0). No third-party music.
- Images in `docs/img/` and `docs/media/` are frames of the story demo.

## Installed, not included

The router needs `relate-db` (`requirements.txt`). The agent image installs its packages from
`bench/docker/agent-requirements.txt` (among them mini-swe-agent, litellm and openai) on top of QF-Bench's sandbox
image. Each is used under its own license; none of their source is copied here.

## Model

Benchmark runs call NVIDIA Nemotron 3 Super 120B (`nvidia/nemotron-3-super-120b-a12b`) on Nebius Token Factory with
the user's own API key, under that service's terms.

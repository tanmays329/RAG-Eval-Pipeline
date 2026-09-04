# RAG Evaluation Pipeline (DeepEval + CI/CD)

A retrieval-augmented generation (RAG) system for a fictional API's support
docs, paired with an automated evaluation suite that runs as a **quality
gate in CI** — every change to the retrieval pipeline, chunking strategy, or
prompt is scored against a golden dataset before it can merge, the same way
unit tests gate application code.

## Why this project exists

Most RAG demos stop at "it answers questions." This one treats **evaluation
as the deliverable**: faithfulness, answer relevancy, and retrieval quality
(contextual precision/recall) are measured automatically, tracked across
pipeline variants, and enforced in GitHub Actions.

## Architecture

```
data/docs/*.md          Source corpus (fictional TaskFlow API docs)
data/golden_dataset.json  18 hand-authored Q&A pairs w/ ground-truth answers
        |
        v
src/rag/ingest.py       Chunk docs -> embed (Ollama) -> store in Chroma
src/rag/pipeline.py     query() = retrieve top-k chunks -> generate answer
        |
        v
tests/test_rag_eval.py  DeepEval test suite: 18 golden questions x 4 metrics
src/eval/run_experiments.py   Sweeps chunk_size/top_k, outputs comparison table
        |
        v
.github/workflows/eval.yml    Runs the suite on every PR touching the pipeline
```

## Results

Latest full run (18 golden questions × 4 metrics, judged by `gpt-oss:120b-cloud`):

**Pass rate: 94.44% (17/18)** — runtime ~7.5 minutes on Ollama Cloud's free tier.

**Known limitation — `tasks-02` (Answer Relevancy, 0.5/0.6):** asked what happens
when a task's status is updated to `done`, the model's answer spent roughly
half its content on what happens when a task *leaves* the `done` state
(the `completed_at` timestamp clearing) rather than staying focused on the
question as asked (what happens when it's *set to* `done`). This is a
genuine partial-relevance issue in generation, not a bug in the eval
pipeline — the docs contain both facts adjacent to each other, and the
model included both instead of just the one asked about. Left as-is
deliberately, since a 100% pass rate on a fully independent LLM-as-judge
score would be a bigger red flag than one honest partial miss.

**Judge model choice matters — a real finding from this project.**
`gpt-oss:20b-cloud` was used as the judge for early iterations and was
unreliable specifically on `AnswerRelevancyMetric`'s two-step
extract-then-score process: it would occasionally return a syntactically
valid but semantically empty extraction like `{"statements": ["JSON:"]}`,
silently corrupting that one metric's score without throwing an error.
Switching the judge to `gpt-oss:120b-cloud` (generation model unchanged)
fixed this completely across repeated runs, and even ran *faster*
(fewer internal retries). This is decoupled in `tests/judge_model.py`
(`JUDGE_MODEL_NAME`), independent of the generation model in
`src/rag/config.py` (`RAG_GEN_MODEL`) — a deliberate design choice that
paid off once this issue surfaced.

### Chunking strategy comparison (quantitative)

Run via `python -m src.eval.run_experiments`, sweeping chunking strategy,
chunk size, and top-k against the full golden dataset:

| chunk_strategy | chunk_size | top_k | faithfulness | answer_relevancy | contextual_precision | contextual_recall |
|---|---|---|---|---|---|---|
| naive | 500 | 3 | 0.981 | 1.000 | 0.833 | 0.917 |
| naive | 500 | 5 | 1.000 | 1.000 | 0.817 | 0.917 |
| naive | 800 | 3 | 1.000 | 0.972 | 0.991 | 0.972 |
| **structured** | **500** | **3** | **1.000** | **1.000** | **0.921** | **0.944** |
| structured | 800 | 3 | 1.000 | 0.981 | 0.949 | 0.972 |

**At equal settings (chunk_size=500, top_k=3)** — the direct
apples-to-apples comparison — structured chunking beats naive on every
metric: faithfulness +0.019, contextual precision +0.088, contextual
recall +0.027.

**Honest caveat:** `naive` with a larger `chunk_size=800` scores even
higher on precision (0.991) than structured at either size tested. This
isn't a contradiction — bigger chunks mean fewer chunk boundaries exist
at all, so there's mechanically less opportunity for a sentence to get
split, which is a blunter version of the same fix. What this small,
controlled eval doesn't capture is the real cost of just enlarging
chunks: more irrelevant content packed into every retrieved unit, which
dilutes embedding specificity and increases token cost per query — costs
that matter more at real corpus scale than they do here. Structure-aware
chunking gets most of the benefit (0.921 vs 0.991 precision) without
that tradeoff, at the *smaller* chunk size.

## Metrics measured (via DeepEval)

| Metric | What it catches |
|---|---|
| **Faithfulness** | Hallucination — does the answer stay grounded in retrieved context? |
| **Answer Relevancy** | Does the answer actually address the question asked? |
| **Contextual Precision** | Did retrieval rank the *relevant* chunks highest? |
| **Contextual Recall** | Did retrieval pull *enough* of what's needed to answer? |

## Setup (Ollama Cloud — recommended)

Generation and judging run on Ollama Cloud's free tier instead of your own
hardware. Only the embedding model runs locally (it's small, ~270MB).

1. **Install Ollama**, then pull the local embedding model and sign in:
   ```bash
   ollama pull nomic-embed-text
   ollama signin
   ```
   `ollama signin` opens a browser to connect your local install to your
   ollama.com account. Once signed in, any model called with a `-cloud`
   suffix (e.g. `gpt-oss:20b-cloud`) is transparently proxied to the cloud
   — no download, no local GPU needed. Free-tier models currently include
   `gemma4:31b`, `gpt-oss:120b`, `gpt-oss:20b`, `nemotron-3-nano:30b`,
   `nemotron-3-super`, and `nemotron-3-ultra` (check
   [ollama.com/settings/usage](https://ollama.com/settings/usage) for the
   current list and your usage limits).

2. **Install Python dependencies:**
   ```bash
   pip install -r requirements.txt
   ```

3. **The judge model is configured in code**, not via the `deepeval
   set-ollama` CLI or `LOCAL_MODEL_NAME` env vars — those proved unreliable
   across DeepEval versions (a CLI-reported "success" that silently didn't
   take effect for `deepeval test run`, or a `LocalModel is missing a
   required parameter` error even with everything set correctly).
   `tests/judge_model.py` constructs a `RobustOllamaModel` directly and
   passes it to every metric via `model=judge`, which sidesteps that whole
   resolution chain. Set the judge model with an env var if you want
   something other than the default:
   ```
   JUDGE_MODEL_NAME=gpt-oss:120b-cloud   # already the default; see Results below
   ```
   `RobustOllamaModel` also patches two real `gpt-oss:20b-cloud`
   compatibility issues that would otherwise crash metric scoring: it
   sometimes wraps structured JSON output in ` ```json ` fences despite a
   schema constraint, and sometimes emits invalid backslash escapes inside
   JSON string values (e.g. from its own markdown-formatted reasoning
   text). Both are stripped/repaired before parsing.

4. **Build the vector index:**
   ```bash
   python -m src.rag.ingest
   ```

5. **Try a query manually:**
   ```bash
   python -m src.rag.pipeline
   ```

**Want a lighter/cheaper judge?** `gpt-oss:20b-cloud` runs faster and uses
less of your free-tier weekly budget, but see the Results section above
for why `gpt-oss:120b-cloud` is the default — it fixed a real reliability
gap in structured-output extraction. Swap it back with `JUDGE_MODEL_NAME`
if you're just experimenting and don't need judge-score reliability.

<details>
<summary>Setup without cloud (fully local, more hardware-intensive)</summary>

If you'd rather run generation locally too (no ollama.com account, no
usage limits, but needs a reasonably powerful machine):

```bash
ollama pull llama3.1:8b
ollama pull nomic-embed-text
```

Then set `RAG_GEN_MODEL=llama3.1:8b` (no `-cloud` suffix) before running
`ingest.py` / `pipeline.py`, and `JUDGE_MODEL_NAME=llama3.1:8b` for the
judge. Everything else in this README works the same either way, though
expect `AnswerRelevancyMetric` reliability to vary with model size/quality
— see the Results section above.
</details>

## Running the evaluation suite

```bash
deepeval test run tests/test_rag_eval.py
```

This runs all 18 golden questions through the live pipeline and asserts
each of the 4 metrics clears its threshold. A failure here is a real,
actionable regression signal — e.g. "contextual recall dropped after
switching to chunk_size=800" tells you retrieval got worse, not just that
"something feels off."

## Comparing pipeline variants

```bash
python -m src.eval.run_experiments
```

Sweeps 4 configurations (chunk size 300/500/800, top-k 3/5) and writes a
comparison table to `results/comparison_table.md`. This is what lets you
answer "what chunking strategy actually performs best?" with data instead
of a guess.

## CI/CD integration

`.github/workflows/eval.yml` runs the DeepEval suite automatically on any
PR touching `src/rag/`, `data/`, or `tests/`. This is the core "CI/CD for
RAG quality" pattern: retrieval/generation quality gates merges the same
way unit tests do.

**Setup for CI:** GitHub Actions runners can't do the interactive browser
sign-in that `ollama signin` requires, so CI authenticates differently —
but uses the *same* local-pass-through code path as local dev, not a
separate one. Ollama's CLI/server automatically picks up an
`OLLAMA_API_KEY` env var for cloud authentication on every command,
including `ollama serve` itself. Create a key at ollama.com → Settings →
Keys, add it as a repo secret named `OLLAMA_API_KEY` (Settings → Secrets
and variables → Actions), and the workflow passes it to the `ollama serve`
step. From there, `-cloud` suffixed models work identically to local dev
— `src/rag/clients.py` and `tests/judge_model.py` don't need any
CI-specific branching. Only the small embedding model is pulled and run
directly on the runner, so CI stays fast and doesn't need a GPU.

**Known limitation:** free-tier Ollama Cloud usage has session/weekly
request caps (visible in your ollama.com account's Usage tab). If your CI
suite runs frequently, you may hit those limits — in which case upgrade
your ollama.com plan, or swap the judge to a different hosted provider
(`deepeval set-openai` / `deepeval set-anthropic`) — the test suite code
doesn't need to change, only the judge configuration.

## Extending this to a real corpus

Swap `data/docs/*.md` for your own documents, then rewrite
`data/golden_dataset.json` with question/answer pairs grounded in that new
corpus. Everything downstream (ingestion, pipeline, tests, CI) works
unchanged.

## Resume framing

> Built a RAG evaluation pipeline using DeepEval, gating merges in CI/CD
> based on faithfulness, answer relevancy, and retrieval quality scored
> against an 18-question golden dataset (94.44% pass rate); diagnosed and
> fixed a naive chunker splitting critical content across chunk
> boundaries, a prompt-formatting leak, and an unreliable small-model
> LLM-judge, using variant sweeps to quantitatively compare chunking
> strategies.

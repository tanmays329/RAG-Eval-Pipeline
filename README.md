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

3. **Point DeepEval at the cloud model as judge.** Depending on your
   DeepEval version, either the CLI command or a `.env` file works — a
   `.env` is included in this repo (DeepEval reads it automatically via
   `python-dotenv`) so this should work with no extra steps:
   ```
   LOCAL_MODEL_NAME=gpt-oss:20b-cloud
   LOCAL_MODEL_BASE_URL=http://localhost:11434/v1
   LOCAL_MODEL_API_KEY=ollama
   ```
   If you'd rather use the CLI instead, try:
   ```bash
   deepeval set-ollama --model=gpt-oss:20b-cloud
   ```
   **Known issue:** on some DeepEval versions, `set-ollama` prints a
   success message but doesn't actually take effect for `deepeval test
   run` — if you hit `DeepEvalError: LocalModel is missing a required
   parameter. Set LOCAL_MODEL_NAME`, that's this bug. The `.env` file
   above is the reliable fix.

4. **Build the vector index:**
   ```bash
   python -m src.rag.ingest
   ```

5. **Try a query manually:**
   ```bash
   python -m src.rag.pipeline
   ```

**Want a stronger judge?** Swap `gpt-oss:20b-cloud` for `gpt-oss:120b-cloud`
in step 3, and set `RAG_GEN_MODEL=gpt-oss:120b-cloud` as an env var before
running the pipeline. Larger models score more reliably but eat into your
free-tier weekly usage faster (check the Usage tab in your ollama.com
account).

<details>
<summary>Setup without cloud (fully local, more hardware-intensive)</summary>

If you'd rather run generation locally too (no ollama.com account, no
usage limits, but needs a reasonably powerful machine):

```bash
ollama pull llama3.1:8b
ollama pull nomic-embed-text
```

Then set `RAG_GEN_MODEL=llama3.1:8b` (no `-cloud` suffix) before running
`ingest.py` / `pipeline.py`, and `deepeval set-ollama llama3.1:8b` for the
judge. Everything else in this README works the same either way.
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
sign-in that `ollama signin` requires, so CI authenticates with an API key
instead. Create one at ollama.com → Settings → Keys, then add it as a repo
secret named `OLLAMA_API_KEY` (Settings → Secrets and variables → Actions).
The workflow then calls `gpt-oss:20b` directly against ollama.com's
OpenAI-compatible endpoint for both generation and judging — only the
small embedding model runs on the runner itself, so CI stays fast and
doesn't need a GPU.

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
> against an 18-question golden dataset; used variant sweeps to
> quantitatively compare chunking and top-k configurations.

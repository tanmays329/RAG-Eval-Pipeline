# RAG Evaluation Pipeline — Full Study Guide

This document is your reference for explaining this project confidently —
what it does, how every piece works, why you made the decisions you made,
and the real bugs you found and fixed along the way. Read it once fully,
then skim the "Likely interview questions" section before any interview.

---

## 1. The 30-second pitch

> "I built a RAG system for API documentation, then built an automated
> evaluation pipeline on top of it using DeepEval — measuring faithfulness,
> answer relevancy, and retrieval quality against an 18-question golden
> dataset, wired into GitHub Actions as a CI quality gate. Along the way I
> found and fixed a real chunking bug where a naive character-based
> chunker was splitting critical sentences across chunk boundaries, and a
> reliability issue where a smaller LLM judge was silently producing
> garbage on one specific metric. Final result: 94.44% pass rate, with the
> one remaining failure being a genuine partial-relevance issue in
> generation, not a bug."

That's the whole story in one breath. Everything below is the detail
behind each claim.

---

## 2. Why this project, and why this shape

**The core idea:** most portfolio RAG projects stop at "I built a chatbot
that answers questions about my docs." That's table stakes now — every
bootcamp grad has one. The differentiated move is treating **evaluation as
the deliverable**: instead of eyeballing whether answers look right, you
build a system that *automatically, quantitatively* measures RAG quality,
and gates code changes on it — the same way unit tests gate application
code changes.

This mirrors how RAG systems are actually operated in industry. A team
shipping a production RAG feature doesn't manually spot-check outputs
forever — they build regression suites so that a change to chunking,
retrieval, or prompting can be verified not to have made things worse
before it ships. That's the "CI/CD for RAG quality" framing.

**Why a fictional corpus (TaskFlow API) instead of real docs?** Two
reasons: (1) avoiding copyright issues with scraping real documentation,
and (2) — more importantly — writing both the corpus *and* the golden
Q&A dataset myself means the ground truth is guaranteed accurate. If I'd
scraped real docs, I'd have had to infer "correct" answers, introducing
my own errors into the eval baseline. Writing both means any eval failure
is real signal, not dataset noise.

---

## 3. Full architecture, file by file

```
data/docs/*.md              6 markdown files: fictional TaskFlow API docs
                             (auth, rate limits, tasks, pagination, webhooks, errors)
data/golden_dataset.json    18 hand-written Q&A pairs with ground-truth answers,
                             each tagged with its expected source document

src/rag/config.py           Central config: model names, chunk size/overlap,
                             top_k, chunking strategy — all overridable via env vars
src/rag/clients.py          Returns configured ollama.Client instances for
                             generation and embeddings (both route through the
                             local Ollama server)
src/rag/ingest.py           Chunking (two strategies — see below) + embedding +
                             storing into a local Chroma vector store
src/rag/pipeline.py         The actual RAG query: retrieve(question) -> top-k
                             chunks -> generate(question, chunks) -> answer.
                             Also has defensive cleanup for a prompt-leak bug
                             (see debugging journey below)

tests/judge_model.py        RobustOllamaModel — a custom subclass of DeepEval's
                             OllamaModel that fixes two real JSON-parsing
                             compatibility issues (see below)
tests/test_rag_eval.py      The actual DeepEval test suite: 18 questions,
                             parametrized, each scored on 4 metrics
tests/conftest.py           Loads .env before pytest collects tests

src/eval/run_experiments.py Sweeps chunking strategy/size/top_k configurations,
                             scores each against the golden dataset, outputs a
                             comparison table (CSV + Markdown)

.github/workflows/eval.yml  GitHub Actions workflow: runs the DeepEval suite
                             on every PR touching src/rag/, data/, or tests/
```

### Data flow (a single query, end to end)

1. **Ingestion** (`ingest.py`, run once via `python -m src.rag.ingest`):
   read all `.md` files → chunk each one → embed each chunk with
   `nomic-embed-text` (running locally via Ollama) → store chunks +
   embeddings + metadata (source filename, chunk index) in a local Chroma
   collection.

2. **Query** (`pipeline.py`, called for every question):
   - `retrieve(question, top_k)`: embed the question with the same
     embedding model, do a vector similarity search against Chroma,
     return the top-k most similar chunks + which source file each came
     from.
   - `generate(question, chunks)`: build a prompt with a system message
     (instructing the model to only use the provided context, say so if
     the context doesn't contain the answer, and never wrap the answer in
     JSON/code fences) + the retrieved chunks + the question, send to the
     generation model (`gpt-oss:20b-cloud` via Ollama Cloud), get back an
     answer, run it through `_strip_preamble_artifacts()` as a defensive
     cleanup pass.
   - Returns a `RagResult`: the question, the answer, the retrieved
     chunks, and their sources.

3. **Evaluation** (`test_rag_eval.py`, run via `deepeval test run`):
   for each of the 18 golden questions, call `query()` to get a real
   answer from the live pipeline, wrap it in a DeepEval `LLMTestCase`
   (input, actual output, retrieval context, expected output), score it
   on 4 metrics using a judge model (`RobustOllamaModel` pointed at
   `gpt-oss:120b-cloud`), assert every metric clears its threshold.

---

## 4. The four metrics, explained properly

This is the part most people can't explain well in interviews — know
this cold.

- **Faithfulness** — does the generated answer avoid contradicting the
  retrieved context? The judge extracts factual claims from the answer,
  then checks each one against the retrieved chunks for contradiction.
  This catches hallucination: the model saying something the context
  doesn't support.

- **Answer Relevancy** — does the answer actually address the question
  asked, without irrelevant padding? The judge extracts "statements" from
  the answer (a separate structured extraction step — this is the step
  that broke with the smaller judge model, see below), then scores what
  fraction of those statements are relevant to the input question.

- **Contextual Precision** — of the chunks retrieval pulled, are the
  *relevant* ones ranked above the irrelevant ones? This is a retrieval
  *ranking* quality metric — it doesn't matter if you retrieved the right
  chunk if it's buried at rank 3 behind two irrelevant ones.

- **Contextual Recall** — did retrieval pull *enough* of what's actually
  needed to construct the expected answer? The judge checks whether each
  sentence of the *expected* (golden) answer is supported by *something*
  in the retrieved context. This catches retrieval gaps — the right
  content existing in your corpus but never getting retrieved.

**Why both precision and recall matter separately:** a retriever could
have perfect recall (always includes the right chunk somewhere in top-k)
but bad precision (buries it at rank 5 with junk ranked higher, which
would hurt real-world generation since LLMs weight earlier context more).
Or perfect precision (whatever it retrieves is relevant) but bad recall
(it just doesn't retrieve enough / the right thing at all). You need both
to actually diagnose a retrieval problem.

---

## 5. Key design decisions and why

**Why DeepEval over RAGAS?** DeepEval is built with a pytest-style
philosophy — `assert_test()`, parametrized test cases, CI-native — which
fits the "quality gate" framing much better than RAGAS's more
metrics-library/data-science-experiment orientation. The story "I have a
test suite that gates merges" is a stronger, more familiar narrative to
an engineering audience than "I computed some offline metrics."

**Why Ollama Cloud instead of OpenAI/Anthropic APIs?** Free tier, and it
demonstrates I can build a real system without depending on paid API
credits — relevant if a hiring team wants to actually run/extend the
project without giving me an API key. The tradeoff (documented in
Results) is judge reliability varies more with smaller free-tier models
than it would with GPT-4-class judges — which itself became a genuine
finding rather than just a limitation.

**Why decouple the judge model from the generation model?**
`RAG_GEN_MODEL` (in `config.py`) and `JUDGE_MODEL_NAME` (in
`judge_model.py`) are independent settings. This is a deliberate
architecture choice, not an accident — it's what let me swap only the
judge to `gpt-oss:120b-cloud` when I found `20b` was unreliable for
one specific metric, without touching generation at all (and without
needing to re-run the whole pipeline more than necessary).

**Why build a custom `RobustOllamaModel` instead of using DeepEval's
`OllamaModel` directly?** Because `gpt-oss:20b-cloud` has two real,
observed compatibility gaps with DeepEval's structured-output expectation
(see debugging journey). Rather than silently accepting occasional
crashes, I subclassed the model to add defensive cleanup — this is a
legitimate "harden the integration between two systems that don't quite
agree" pattern, not a hack.

**Why write a custom structure-aware chunker instead of just tuning
`chunk_size`?** Because the actual root cause of a retrieval failure I
found was structural, not a size-tuning problem — the naive chunker was
slicing a bullet point's key detail across a chunk boundary regardless of
what size you set. Tuning chunk_size around a boundary bug just moves the
boundary; it doesn't fix the underlying issue. The real fix was changing
*how* text gets split (never split mid-paragraph/mid-bullet) rather than
*where* (some fixed character count).

---

## 6. The full debugging journey (your best interview material)

This is genuinely the strongest part of the project to talk about,
because it shows real diagnostic thinking, not just "I followed a
tutorial." Know each of these well enough to explain in 30 seconds.

### Bug 1: Naive chunking split critical content mid-sentence
**Symptom:** the eval suite consistently scored 0.0 on Contextual
Precision/Recall for one specific question ("what to do about a
persistent 500 error"), across multiple runs — not random noise, a
reproducible failure.
**Diagnosis:** I directly inspected what the chunker produced for that
document and found the exact boundary: `...Something went wrong on
TaskFlow's end. These` | `are logged automatically and our team is
alerted...` — split in the middle of the sentence containing the actual
answer (logging/alerting/`request_id`). One resulting chunk *looked*
relevant (contained "500 Internal Server Error") but had none of the real
answer; the other had the real answer but started on a broken word
fragment, hurting its embedding similarity to the query.
**Fix:** wrote a structure-aware chunker that packs whole
paragraphs/bullet points into chunks instead of blindly slicing by
character count, falling back to character-splitting only for a single
unit that alone exceeds the chunk size limit.
**Quantitative proof:** ran the experiment sweep (`run_experiments.py`)
comparing naive vs. structured chunking at equal settings (chunk_size=500,
top_k=3): structured chunking won on every metric — faithfulness
0.981→1.000, contextual precision 0.833→0.921, contextual recall
0.917→0.944. **Important nuance to know for follow-up questions:** naive
chunking with a *larger* chunk_size (800) actually scored even higher on
precision (0.991) than structured at either size tested. This isn't a
contradiction — bigger chunks simply have fewer boundaries at all, so
there's mechanically less chance of a mid-sentence split, which is a
blunter version of the same underlying fix. The real cost that doesn't
show up in this small controlled eval: larger chunks pack more irrelevant
content into every retrieval, diluting embedding specificity and
increasing token cost per query at real scale. Structure-aware chunking
gets most of the precision benefit (0.921 vs 0.991) at the *smaller*
chunk size, without that tradeoff — a more surgical fix than just
"make chunks bigger."
**Why this matters for the story:** this is a *root cause* fix, not a
parameter tweak. It demonstrates actually reading the failure output
rather than guessing at hyperparameters — and being able to explain the
honest limits of your own experiment (rather than overselling "my fix
wins on everything") is itself a signal of rigor in an interview.

### Bug 2: A prompt-formatting leak ("JSON:" artifacts)
**Symptom:** some generated answers had a stray `"JSON:"` label prefixed
(or, in worse cases, the *entire* answer degenerated to just that one
word), dragging down Answer Relevancy scores despite the retrieved
context being correct.
**Diagnosis:** the source docs contain fenced JSON code examples (webhook
payloads, error response shapes), and the generation model was
echoing a "JSON:" preamble out of habit, likely pattern-matching on
having just read JSON-formatted context.
**Fix:** two layers — (1) hardened the system prompt to explicitly
instruct plain-prose-only output, no labels or code fences, and (2) added
a defensive regex-based cleanup pass (`_strip_preamble_artifacts`) that
strips a leaked leading label, and separately catches the case where the
*entire* answer degenerated to just a bare label (treating it as an
empty answer rather than leaking the artifact into the eval).
**Why this matters:** shows defense-in-depth thinking — don't just fix
the prompt and hope, add a code-level safety net too, since LLM outputs
are never 100% reliably instructable.

### Bug 3: The DeepEval CLI/env-var judge configuration was unreliable
**Symptom:** `deepeval set-ollama --model=...` reported success, but
`deepeval test run` still crashed with `DeepEvalError: LocalModel is
missing a required parameter`. Env vars (`LOCAL_MODEL_NAME` etc.) and
even a `.env` file with `python-dotenv` auto-loading didn't reliably fix
it either, across multiple config attempts.
**Diagnosis:** rather than keep chasing an increasingly fragile
configuration-resolution chain across CLI persisted state, env vars, and
`.env` loading order, I found DeepEval's own metrics accept a `model=`
kwarg directly — constructing the judge model explicitly in Python code
bypasses the whole brittle resolution chain entirely.
**Fix:** `tests/judge_model.py`'s `get_judge_model()` constructs an
`OllamaModel` (later `RobustOllamaModel`) instance directly and every
metric in the test suite is instantiated with `model=judge` explicitly.
**Why this matters:** shows knowing when to stop debugging a
configuration system and use a more explicit, more testable code path
instead — a good instinct in real engineering, not just persistence for
its own sake.

### Bug 4: The judge model wrapped JSON output in markdown code fences
**Symptom:** `pydantic_core.ValidationError: Invalid JSON... input_value=
'```json\n{...}\n```'` — DeepEval requests raw JSON via a schema
constraint, but the judge model sometimes wraps it in ` ```json ` fences
anyway, crashing the parser.
**Fix:** subclassed `OllamaModel` into `RobustOllamaModel`, overriding
`generate`/`a_generate` to strip leading/trailing code fences from the
raw response before passing it to `schema.model_validate_json()`.

### Bug 5: The judge model emitted invalid JSON escape sequences
**Symptom:** a *different* JSON parsing crash — `invalid escape at line 5
column 48` — on a different question, even after the code-fence fix.
**Diagnosis:** the judge's own reasoning text sometimes contains markdown
formatting like `` \`limit\` `` (a literal backslash before a backtick),
which isn't a valid JSON string escape sequence, breaking strict parsing
even with fences already stripped.
**Fix:** added a repair pass — if the first parse attempt fails, escape
any backslash not followed by a valid JSON escape character (`" \ / b f
n r t u`) and retry once before giving up and surfacing the real error.
**Why bugs 4 and 5 matter together:** they show iterative root-causing —
the first fix (fences) was necessary but not sufficient; a second, related
but distinct failure mode surfaced once the first was fixed, and I didn't
assume the first fix "solved JSON parsing" — I kept diagnosing based on
the actual new error.

### Bug 6: The 20B judge model was unreliable specifically on one metric
**Symptom:** `AnswerRelevancyMetric` would sometimes fail with reasoning
like *"the answer only contains the placeholder 'JSON:'"* — even when the
actual pipeline answer, visible right there in the test case object, was
completely clean prose with no such artifact. Precision/Recall scored
correctly on the *same* test case using the *same* retrieved context.
**Diagnosis:** `AnswerRelevancyMetric` internally works in two steps — it
first asks the judge to *extract statements* from the answer via a
separate structured-JSON call, then scores relevance based on those
extracted statements. The smaller judge model was occasionally producing
a degenerate but syntactically-valid extraction like `{"statements":
["JSON:"]}` — garbage in, garbage out, but with no crash to signal
anything went wrong.
**Fix:** switched only the judge model (not generation) to
`gpt-oss:120b-cloud`. Confirmed with a targeted rerun of just the
previously-failing questions: 0/5 → 5/5 passing, and the larger model
even ran *faster* (apparently fewer internal retry cycles needed).
**Why this matters:** this is the single best "real engineering finding"
in the whole project — it demonstrates understanding that an LLM-as-judge
is itself a component with its own reliability characteristics that need
verifying, not an infallible oracle. Small judge models can silently
produce plausible-looking garbage on specific sub-tasks.

### Infrastructure issues (worth knowing but less interesting as stories)
- **Windows venv path baking**: virtual environments bake absolute paths
  into their launcher `.exe` stubs — moving/renaming the project folder
  after creating the venv breaks it; had to delete and recreate.
- **`portalocker`/Windows file locking**: DeepEval's local test-run cache
  needs `portalocker[win32]` on Windows for proper file locking; without
  it, a caching side-effect could even overwrite a genuinely passing
  result with a false pytest failure — fixed by installing the right
  extra.
- **`python` vs `python3`**: Windows doesn't reliably have a `python3`
  alias; using `python3 -m venv` silently did nothing in some cases.
- **DeepEval timeout tuning**: Ollama Cloud's free tier can be slow under
  DeepEval's concurrent judge calls, hitting the default 60s per-task
  timeout — raised via `DEEPEVAL_PER_TASK_TIMEOUT_SECONDS=180`.

---

## 7. Final results, and how to interpret them honestly

**94.44% pass rate (17/18)** on the full golden dataset, judged by
`gpt-oss:120b-cloud`, in ~7.5 minutes.

The one failure (`tasks-02`, Answer Relevancy 0.5/0.6) is a **real
partial-relevance issue in generation**: asked what happens when a task's
status is set to `done`, the model's answer spent about half its content
on what happens when a task *leaves* `done` (the timestamp-clearing
behavior) — both facts are true and both are in the docs, adjacent to
each other, but only one was actually asked about.

**The honest framing for this in an interview:** a 100% pass rate would
actually be slightly suspicious for an independent LLM-judge-scored
suite — it would suggest either the judge is too lenient or the questions
are too easy. One legitimate partial-relevance miss is evidence the
suite is doing real work, not rubber-stamping.

---

## 8. Likely interview questions and how to answer them

**"Why is this better than a normal RAG chatbot project?"**
Most RAG projects stop at "it works" based on eyeballing a few outputs.
This one treats measurement as the actual deliverable — an automated,
quantitative, CI-integrated suite that would catch a regression in
retrieval or generation quality before it ships, the same way unit tests
catch code regressions.

**"Walk me through what happens when a question comes in."**
Use the data-flow section above — retrieve top-k chunks by embedding
similarity, build a prompt with those chunks as context, generate an
answer, and (in the eval suite) score that answer against a golden
expected answer on four independent dimensions.

**"What was the hardest bug you ran into?"**
The judge-model reliability issue (Bug 6) — because it wasn't a crash, it
was a *silent* wrong answer that looked like a real generation problem
until I noticed the pipeline's actual answer (visible in the test case
object) didn't match what the judge's reasoning claimed it saw. That's
what pointed me at the judge's internal extraction step rather than my
own code.

**"Your naive chunker with a bigger chunk_size scored almost as well as
your structured chunker — did your fix actually matter?"**
Yes, and it's worth explaining precisely: at *equal* chunk_size, structured
chunking clearly wins on every metric (precision +0.088, recall +0.027,
faithfulness +0.019). The naive-800 result isn't a contradiction — it's a
blunter version of the same underlying insight (fewer chunk boundaries =
fewer chances to split a sentence), achieved by just making chunks bigger
rather than smarter. The cost that doesn't show up in this small,
controlled corpus: bigger chunks mean more irrelevant content packed into
every retrieval, which dilutes embedding specificity and increases token
cost per query — real costs at production scale that this eval is too
small to surface cleanly. Structure-aware chunking gets most of the
benefit without paying that cost, at a smaller chunk size. Knowing this
nuance, rather than only quoting the headline "structured wins," is the
actual point of running a comparison sweep instead of just eyeballing one
number.

**"How would you extend this to a real production RAG system?"**
Swap the fictional corpus for real docs and rewrite the golden dataset
against them (the architecture doesn't change). For a stronger judge,
swap in a GPT-4-class model via `deepeval set-openai`/`set-anthropic` —
the test suite code doesn't need to change, only judge configuration
(this is literally documented as a to-do in the README). Add more golden
questions covering edge cases and multi-hop questions. Track pass rate
over time as a real metric, not just pass/fail per run.

**"What would you do differently if you started over?"**
Probably decouple the judge model from generation from the start (I
ended up doing this, but discovered *why* it mattered partway through)
— and I'd add the structure-aware chunker as the default from day one
rather than discovering the naive chunker's boundary bug through a
production-like failure. Both are things a more experienced RAG engineer
might anticipate; I found them empirically, which is a fine way to learn
but slower.

**"How do you know your golden dataset answers are actually correct?"**
Because I wrote both the documentation corpus and the golden Q&A pairs
myself, specifically so the ground truth is guaranteed accurate — this
was a deliberate choice to avoid the alternative failure mode of scraping
real docs and then having to *infer* correct answers, which would
introduce my own errors into the baseline the eval suite measures against.

---

## 9. One-line file cheat-sheet (for quick lookup mid-conversation)

| File | One-line purpose |
|---|---|
| `src/rag/config.py` | All tunable settings (models, chunk size, top_k, strategy) |
| `src/rag/clients.py` | Ollama client factory (generation + embeddings) |
| `src/rag/ingest.py` | Chunk + embed + store docs into Chroma; two chunking strategies |
| `src/rag/pipeline.py` | `query()` = retrieve + generate; prompt-leak cleanup |
| `tests/judge_model.py` | Custom robust judge model (fences + escape repair) |
| `tests/test_rag_eval.py` | The actual 18-question × 4-metric DeepEval suite |
| `tests/conftest.py` | Loads `.env` before pytest runs |
| `src/eval/run_experiments.py` | Sweeps chunking config, outputs comparison table |
| `data/docs/*.md` | The fictional TaskFlow API documentation corpus |
| `data/golden_dataset.json` | 18 hand-written Q&A pairs, ground truth |
| `.github/workflows/eval.yml` | CI: runs the suite on every relevant PR |

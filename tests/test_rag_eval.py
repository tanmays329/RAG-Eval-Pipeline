"""
DeepEval test suite for the TaskFlow RAG pipeline.

Run locally with:
    deepeval test run tests/test_rag_eval.py

This runs the live RAG pipeline (retrieval + generation via Ollama) against
every question in the golden dataset, and asserts each metric clears a
minimum threshold. A failing assertion here should block a merge in CI,
exactly like a normal pytest failure would.

The judge model is constructed explicitly in code (see judge_model.py)
rather than relying on `deepeval set-ollama` / env vars -- CLI-configured
judges proved unreliable across DeepEval versions/platforms, while passing
`model=` directly to each metric always works.

Prerequisites (local dev, using Ollama Cloud):
    ollama pull nomic-embed-text      # embeddings still run locally
    ollama signin                     # connects to Ollama Cloud
    python -m src.rag.ingest          # builds the vector index once

Prerequisites (CI, using the direct cloud API):
    export OLLAMA_API_KEY=...
    (see .github/workflows/eval.yml for the full CI setup)
"""

import json
import os

import pytest
from deepeval import assert_test
from deepeval.metrics import (
    AnswerRelevancyMetric,
    ContextualPrecisionMetric,
    ContextualRecallMetric,
    FaithfulnessMetric,
)
from deepeval.test_case import LLMTestCase

from src.rag.pipeline import query
from tests.judge_model import get_judge_model

GOLDEN_DATASET_PATH = os.path.join(
    os.path.dirname(__file__), "..", "data", "golden_dataset.json"
)

# Thresholds are intentionally conservative since the judge is a small cloud
# model (gpt-oss:20b), not GPT-4. Tighten these if you swap in a stronger judge.
FAITHFULNESS_THRESHOLD = 0.7
ANSWER_RELEVANCY_THRESHOLD = 0.6
CONTEXTUAL_PRECISION_THRESHOLD = 0.5
CONTEXTUAL_RECALL_THRESHOLD = 0.5


def load_golden_dataset() -> list[dict]:
    with open(GOLDEN_DATASET_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


GOLDEN_CASES = load_golden_dataset()


@pytest.mark.parametrize(
    "golden", GOLDEN_CASES, ids=[g["id"] for g in GOLDEN_CASES]
)
def test_rag_pipeline_quality(golden):
    """Run one golden question through the live pipeline and score it."""
    result = query(golden["question"])

    test_case = LLMTestCase(
        input=golden["question"],
        actual_output=result.answer,
        retrieval_context=result.retrieved_chunks,
        expected_output=golden["expected_answer"],
        context=result.retrieved_chunks,
    )

    judge = get_judge_model()
    faithfulness = FaithfulnessMetric(threshold=FAITHFULNESS_THRESHOLD, model=judge)
    answer_relevancy = AnswerRelevancyMetric(
        threshold=ANSWER_RELEVANCY_THRESHOLD, model=judge
    )
    contextual_precision = ContextualPrecisionMetric(
        threshold=CONTEXTUAL_PRECISION_THRESHOLD, model=judge
    )
    contextual_recall = ContextualRecallMetric(
        threshold=CONTEXTUAL_RECALL_THRESHOLD, model=judge
    )

    assert_test(
        test_case,
        [faithfulness, answer_relevancy, contextual_precision, contextual_recall],
    )

"""
Sweeps pipeline variants (chunk size, top-k) and scores each variant against
the golden dataset using DeepEval metrics directly (no pytest), producing a
comparison table saved to results/comparison_table.md and .csv.

This answers: "which chunking/retrieval config actually performs best?" --
the core deliverable of the RAG evaluation pipeline project.

Usage:
    python -m src.eval.run_experiments
"""

import csv
import itertools
import json
import os
import statistics

from dotenv import load_dotenv

load_dotenv()

from deepeval.metrics import (
    AnswerRelevancyMetric,
    ContextualPrecisionMetric,
    ContextualRecallMetric,
    FaithfulnessMetric,
)
from deepeval.test_case import LLMTestCase

from src.rag import config
from src.rag.ingest import build_index
from src.rag.pipeline import query
from tests.judge_model import get_judge_model

GOLDEN_DATASET_PATH = os.path.join(
    os.path.dirname(__file__), "..", "..", "data", "golden_dataset.json"
)
RESULTS_DIR = os.path.join(os.path.dirname(__file__), "..", "..", "results")

# Variants to sweep: (chunk_strategy, chunk_size, chunk_overlap, top_k)
# The "naive" vs "structured" rows are the headline comparison: this is
# what caught (and fixed) a real retrieval failure where a naive character
# chunker split a critical sentence across a chunk boundary.
VARIANTS = [
    {"chunk_strategy": "naive", "chunk_size": 500, "chunk_overlap": 50, "top_k": 3},
    {"chunk_strategy": "naive", "chunk_size": 500, "chunk_overlap": 50, "top_k": 5},
    {"chunk_strategy": "naive", "chunk_size": 800, "chunk_overlap": 80, "top_k": 3},
    {"chunk_strategy": "structured", "chunk_size": 500, "chunk_overlap": 50, "top_k": 3},
    {"chunk_strategy": "structured", "chunk_size": 800, "chunk_overlap": 80, "top_k": 3},
]


def load_golden_dataset() -> list[dict]:
    with open(GOLDEN_DATASET_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


def score_variant(variant: dict, golden_cases: list[dict]) -> dict:
    print(f"\n=== Variant: {variant} ===")
    build_index(
        chunk_size=variant["chunk_size"],
        chunk_overlap=variant["chunk_overlap"],
        chunk_strategy=variant["chunk_strategy"],
    )

    faithfulness_scores, relevancy_scores = [], []
    precision_scores, recall_scores = [], []
    judge = get_judge_model()

    for golden in golden_cases:
        result = query(golden["question"], top_k=variant["top_k"])
        test_case = LLMTestCase(
            input=golden["question"],
            actual_output=result.answer,
            retrieval_context=result.retrieved_chunks,
            expected_output=golden["expected_answer"],
            context=result.retrieved_chunks,
        )

        faithfulness = FaithfulnessMetric(model=judge)
        relevancy = AnswerRelevancyMetric(model=judge)
        precision = ContextualPrecisionMetric(model=judge)
        recall = ContextualRecallMetric(model=judge)

        for metric, bucket in [
            (faithfulness, faithfulness_scores),
            (relevancy, relevancy_scores),
            (precision, precision_scores),
            (recall, recall_scores),
        ]:
            metric.measure(test_case)
            bucket.append(metric.score)

        print(f"  {golden['id']}: done")

    return {
        **variant,
        "faithfulness": statistics.mean(faithfulness_scores),
        "answer_relevancy": statistics.mean(relevancy_scores),
        "contextual_precision": statistics.mean(precision_scores),
        "contextual_recall": statistics.mean(recall_scores),
    }


def main():
    os.makedirs(RESULTS_DIR, exist_ok=True)
    golden_cases = load_golden_dataset()

    rows = [score_variant(variant, golden_cases) for variant in VARIANTS]

    # CSV output
    csv_path = os.path.join(RESULTS_DIR, "comparison_table.csv")
    with open(csv_path, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)

    # Markdown output
    md_path = os.path.join(RESULTS_DIR, "comparison_table.md")
    headers = list(rows[0].keys())
    with open(md_path, "w") as f:
        f.write("| " + " | ".join(headers) + " |\n")
        f.write("|" + "|".join(["---"] * len(headers)) + "|\n")
        for row in rows:
            f.write(
                "| "
                + " | ".join(
                    f"{v:.3f}" if isinstance(v, float) else str(v)
                    for v in row.values()
                )
                + " |\n"
            )

    print(f"\nSaved comparison table to {csv_path} and {md_path}")


if __name__ == "__main__":
    main()

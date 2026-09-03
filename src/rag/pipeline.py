"""
The core RAG query function: retrieve relevant chunks for a question, then
generate an answer grounded in those chunks using an Ollama model.
"""

import re
from dataclasses import dataclass, field

import chromadb

from src.rag import config
from src.rag.clients import get_generation_client_and_model
from src.rag.ingest import embed


SYSTEM_PROMPT = """You are a support assistant answering questions about the \
TaskFlow API using only the provided documentation excerpts.

Rules:
- Only answer using information contained in the context below.
- If the context does not contain the answer, say so explicitly. Do not guess.
- Be concise and technically precise. Cite specifics (status codes, field \
names, limits) exactly as they appear in the context.
- Respond in plain prose sentences only. Never prefix your answer with labels \
like "JSON:", "Answer:", or similar, and never wrap your answer in code \
fences or JSON -- even though the context below may contain JSON examples, \
your own response should be plain text.
"""


@dataclass
class RagResult:
    question: str
    answer: str
    retrieved_chunks: list[str] = field(default_factory=list)
    sources: list[str] = field(default_factory=list)


def retrieve(
    question: str,
    top_k: int = config.TOP_K,
    chroma_dir: str = config.CHROMA_DIR,
    collection_name: str = config.COLLECTION_NAME,
) -> tuple[list[str], list[str]]:
    """Retrieve the top_k most relevant chunks for a question."""
    client = chromadb.PersistentClient(path=chroma_dir)
    collection = client.get_collection(collection_name)

    query_embedding = embed([question])[0]
    results = collection.query(query_embeddings=[query_embedding], n_results=top_k)

    chunks = results["documents"][0]
    sources = [m["source"] for m in results["metadatas"][0]]
    return chunks, sources


def generate(question: str, context_chunks: list[str]) -> str:
    """Generate an answer grounded in the retrieved context chunks, via
    Ollama Cloud (see src/rag/clients.py for local-vs-CI mode selection)."""
    context = "\n\n---\n\n".join(context_chunks)
    user_prompt = f"Context:\n{context}\n\nQuestion: {question}\n\nAnswer:"

    client, model = get_generation_client_and_model()
    response = client.chat(
        model=model,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_prompt},
        ],
    )
    return _strip_preamble_artifacts(response["message"]["content"])


# Matches a stray leading label like "JSON:", "Answer:", "Response:" (with
# optional markdown bold/code-fence wrapping) that the model occasionally
# echoes from the JSON examples in the source docs, even with the system
# prompt instructing it not to.
_CODE_FENCE_RE = re.compile(r"^```(?:json)?\s*", re.IGNORECASE)
_LABEL_PREAMBLE_RE = re.compile(
    r'^[\s*_"]*\b(JSON|Answer|Response)\b[\s*_"]*:[\s*_"]*',
    re.IGNORECASE,
)
# Safety net: if, after stripping the leading preamble, the ENTIRE remaining
# text is nothing but a bare label (with or without a colon -- e.g. the
# model's whole response degenerated to just "JSON:" or "**JSON**"), treat
# it as an empty answer rather than leaking the artifact into the eval.
_BARE_LABEL_ONLY_RE = re.compile(
    r'^[\s*_"]*\b(JSON|Answer|Response)\b[\s*_"]*:?[\s*_"]*$',
    re.IGNORECASE,
)


def _strip_preamble_artifacts(text: str) -> str:
    """Defensive cleanup: strip a leaked "JSON:"/"**Answer:**" style preamble
    if the model produces one despite the system prompt instruction not to."""
    text = text.strip()
    text = _CODE_FENCE_RE.sub("", text)
    text = _LABEL_PREAMBLE_RE.sub("", text, count=1)
    text = text.strip()
    if _BARE_LABEL_ONLY_RE.match(text):
        text = ""
    return text.strip()


def query(question: str, top_k: int = config.TOP_K) -> RagResult:
    """Full RAG query: retrieve + generate."""
    chunks, sources = retrieve(question, top_k=top_k)
    answer = generate(question, chunks)
    return RagResult(
        question=question,
        answer=answer,
        retrieved_chunks=chunks,
        sources=sources,
    )


if __name__ == "__main__":
    result = query("What happens if I exceed my rate limit?")
    print("Q:", result.question)
    print("Sources:", result.sources)
    print("A:", result.answer)

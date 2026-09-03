"""
Ingests markdown docs from DOCS_DIR, chunks them, embeds them with an Ollama
embedding model, and stores them in a local Chroma vector store.

Usage:
    python -m src.rag.ingest
"""

import glob
import os
import re

import chromadb

from src.rag import config
from src.rag.clients import get_embedding_client


def load_documents(docs_dir: str) -> list[dict]:
    """Load all markdown files from docs_dir into (source, text) pairs."""
    documents = []
    for path in sorted(glob.glob(os.path.join(docs_dir, "*.md"))):
        with open(path, "r", encoding="utf-8") as f:
            text = f.read()
        documents.append({"source": os.path.basename(path), "text": text})
    return documents


def chunk_text(text: str, chunk_size: int, chunk_overlap: int) -> list[str]:
    """Naive sliding-window character chunker with overlap.

    Kept as the "before" baseline for the comparison table: it's fast and
    simple, but as the eval suite discovered, it can slice a sentence (or a
    single bullet point) in half right at a chunk boundary -- see
    chunk_text_structured() below for the fix.
    """
    if chunk_overlap >= chunk_size:
        raise ValueError("chunk_overlap must be smaller than chunk_size")

    chunks = []
    start = 0
    while start < len(text):
        end = start + chunk_size
        chunk = text[start:end].strip()
        if chunk:
            chunks.append(chunk)
        start += chunk_size - chunk_overlap
    return chunks


def _split_units(text: str) -> list[str]:
    """Split text into coherent units: blank-line-separated paragraphs, or
    individual lines within a paragraph that itself spans multiple lines
    (e.g. a markdown bullet list, where each "- `500 ...`: ..." line is its
    own semantic unit). This is what lets the structured chunker below pack
    chunks without ever cutting a bullet point or sentence in half."""
    paragraphs = [p for p in re.split(r"\n\s*\n", text) if p.strip()]
    units = []
    for para in paragraphs:
        lines = [line for line in para.split("\n") if line.strip()]
        if len(lines) > 1:
            units.extend(lines)
        else:
            units.append(para)
    return units


def chunk_text_structured(text: str, chunk_size: int, chunk_overlap: int) -> list[str]:
    """Structure-aware chunker: packs whole paragraphs/bullet points into
    chunks up to chunk_size, never splitting a unit mid-sentence. Falls back
    to chunk_text() only for a single unit that alone exceeds chunk_size
    (rare with this corpus).

    This directly fixes the retrieval failure found by the eval suite: the
    naive chunker split the "500 Internal Server Error" bullet's key detail
    (logging/alerting/request_id) across a chunk boundary, so it never
    scored above 0 on contextual precision/recall for that question.
    """
    units = _split_units(text)
    chunks: list[str] = []
    current_units: list[str] = []
    current_len = 0

    def flush():
        if current_units:
            chunks.append("\n".join(current_units).strip())

    for unit in units:
        addition = len(unit) + (1 if current_units else 0)  # +1 for newline
        if current_len + addition <= chunk_size or not current_units:
            current_units.append(unit)
            current_len += addition
        else:
            flush()
            current_units = [unit]
            current_len = len(unit)

        # A single unit larger than chunk_size on its own: fall back to
        # character splitting, but only for that one oversized unit.
        if current_len > chunk_size and len(current_units) == 1:
            oversized = current_units[0]
            current_units = []
            current_len = 0
            chunks.extend(chunk_text(oversized, chunk_size, chunk_overlap))

    flush()
    return [c for c in chunks if c]


CHUNKERS = {
    "naive": chunk_text,
    "structured": chunk_text_structured,
}


def embed(texts: list[str]) -> list[list[float]]:
    """Embed a batch of texts using the local Ollama embedding model."""
    client = get_embedding_client()
    embeddings = []
    for text in texts:
        response = client.embeddings(model=config.EMBEDDING_MODEL, prompt=text)
        embeddings.append(response["embedding"])
    return embeddings


def build_index(
    docs_dir: str = config.DOCS_DIR,
    chroma_dir: str = config.CHROMA_DIR,
    collection_name: str = config.COLLECTION_NAME,
    chunk_size: int = config.CHUNK_SIZE,
    chunk_overlap: int = config.CHUNK_OVERLAP,
    chunk_strategy: str = config.CHUNK_STRATEGY,
) -> int:
    """Build (or rebuild) the vector index. Returns number of chunks indexed."""
    if chunk_strategy not in CHUNKERS:
        raise ValueError(
            f"Unknown chunk_strategy '{chunk_strategy}', expected one of "
            f"{list(CHUNKERS)}"
        )
    chunker = CHUNKERS[chunk_strategy]

    client = chromadb.PersistentClient(path=chroma_dir)

    # Rebuild fresh each time so experiment variants don't mix chunk sizes.
    try:
        client.delete_collection(collection_name)
    except Exception:
        pass
    collection = client.create_collection(collection_name)

    documents = load_documents(docs_dir)
    if not documents:
        raise RuntimeError(f"No .md files found in {docs_dir}")

    all_chunks, all_ids, all_metadatas = [], [], []
    for doc in documents:
        chunks = chunker(doc["text"], chunk_size, chunk_overlap)
        for i, chunk in enumerate(chunks):
            all_chunks.append(chunk)
            all_ids.append(f"{doc['source']}::chunk{i}")
            all_metadatas.append({"source": doc["source"], "chunk_index": i})

    print(
        f"Embedding {len(all_chunks)} chunks from {len(documents)} documents "
        f"(strategy={chunk_strategy})..."
    )
    embeddings = embed(all_chunks)

    collection.add(
        ids=all_ids,
        documents=all_chunks,
        embeddings=embeddings,
        metadatas=all_metadatas,
    )
    print(f"Indexed {len(all_chunks)} chunks into collection '{collection_name}'.")
    return len(all_chunks)


if __name__ == "__main__":
    build_index()

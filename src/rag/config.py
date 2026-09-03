"""
Central config for the RAG pipeline. Change these values to run different
experiment variants (used by experiments.py for the comparison table).
"""

import os

# --- Ollama Cloud models ---
# Free-tier cloud models (check your current list at ollama.com/settings/usage):
#   gemma4:31b, gpt-oss:120b, gpt-oss:20b,
#   nemotron-3-nano:30b, nemotron-3-super, nemotron-3-ultra
#
# Generation runs on Ollama Cloud instead of your own hardware. All requests
# go through the local Ollama server (localhost:11434), which transparently
# proxies "-cloud" suffixed models to Ollama Cloud once authenticated --
# either via `ollama signin` (local dev) or an OLLAMA_API_KEY env var
# (CI/headless machines; Ollama's CLI/server picks this up automatically for
# every command, including `ollama serve`, no interactive signin needed).
GENERATION_MODEL = os.getenv("RAG_GEN_MODEL", "gpt-oss:20b-cloud")

# Embeddings also run through the local Ollama server -- there's no cloud
# embedding model in the free tier, and embedding models are small/cheap
# enough to run on CPU (only ~270MB for nomic-embed-text).
EMBEDDING_MODEL = os.getenv("RAG_EMBED_MODEL", "nomic-embed-text")

LOCAL_OLLAMA_HOST = os.getenv("OLLAMA_HOST", "http://localhost:11434")

# --- Chunking ---
CHUNK_SIZE = int(os.getenv("RAG_CHUNK_SIZE", "500"))       # characters
CHUNK_OVERLAP = int(os.getenv("RAG_CHUNK_OVERLAP", "50"))  # characters
# "structured" (default) packs whole paragraphs/bullets into chunks and never
# splits one mid-sentence. "naive" is a plain sliding character window, kept
# as the baseline the eval suite used to catch the structured fix's value.
CHUNK_STRATEGY = os.getenv("RAG_CHUNK_STRATEGY", "structured")

# --- Retrieval ---
TOP_K = int(os.getenv("RAG_TOP_K", "3"))

# --- Paths ---
DOCS_DIR = os.getenv("RAG_DOCS_DIR", "data/docs")
CHROMA_DIR = os.getenv("RAG_CHROMA_DIR", ".chroma")
COLLECTION_NAME = os.getenv("RAG_COLLECTION", "taskflow_docs")

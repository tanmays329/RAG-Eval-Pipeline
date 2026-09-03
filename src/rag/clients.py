"""
Returns a configured ollama.Client instance for generation and embeddings.

Both local dev and CI go through the local Ollama server (localhost:11434
by default). "-cloud" suffixed models are transparently proxied to Ollama
Cloud once authenticated -- via `ollama signin` locally, or an
OLLAMA_API_KEY env var in CI (Ollama's CLI/server picks this up
automatically for every command, including `ollama serve`).
"""

import ollama

from src.rag import config


def get_generation_client_and_model() -> tuple[ollama.Client, str]:
    """Client + model name for generation."""
    client = ollama.Client(host=config.LOCAL_OLLAMA_HOST)
    return client, config.GENERATION_MODEL


def get_embedding_client() -> ollama.Client:
    """Embeddings also run through the local Ollama server."""
    return ollama.Client(host=config.LOCAL_OLLAMA_HOST)

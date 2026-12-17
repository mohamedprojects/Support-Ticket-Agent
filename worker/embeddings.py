"""Turns text into vectors, on this PC. Similar meanings give similar vectors."""

from functools import lru_cache

MODEL = "BAAI/bge-small-en-v1.5"  # 384 dimensions, reads up to 512 tokens

# The model was trained with this instruction in front of searches, but not of documents
SEARCH_PREFIX = "Represent this sentence for searching relevant passages: "


@lru_cache
def get_model():
    from sentence_transformers import SentenceTransformer  # slow to import: only when needed

    return SentenceTransformer(MODEL, device="cpu")


def embed_documents(texts: list[str]) -> list[str]:
    vectors = get_model().encode(texts, normalize_embeddings=True, show_progress_bar=False)
    return [_to_sql(v) for v in vectors]


def embed_search(text: str) -> str:
    return _to_sql(get_model().encode(SEARCH_PREFIX + text, normalize_embeddings=True, show_progress_bar=False))


def _to_sql(vector) -> str:
    """The text format pgvector reads: [0.1,0.2,...]"""
    return "[" + ",".join(f"{x:.7g}" for x in vector.tolist()) + "]"

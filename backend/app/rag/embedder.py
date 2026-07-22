from functools import lru_cache  #remember result of the function so like reuseing the same file instead of loading it again and again

from sentence_transformers import SentenceTransformer


@lru_cache(maxsize=1) #these are files that are stored so it doesnt have to load the model again and again, it will just use the cached version of the model
def get_embedding_model() -> SentenceTransformer:
    """Load the embedding model once, preferring the local cache when available."""
    try:
        return SentenceTransformer("all-MiniLM-L6-v2", local_files_only=True)
    except Exception:
        return SentenceTransformer("all-MiniLM-L6-v2")


def create_embedding(text: str) -> list[float]:
    """Create a 384-dimension embedding for pgvector storage/search."""
    if not text or not text.strip():
        raise ValueError("Text cannot be empty")

    embedding = get_embedding_model().encode(text.strip(), normalize_embeddings=True)
    return embedding.tolist() #array to list

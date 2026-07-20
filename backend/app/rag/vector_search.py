import re

from sqlalchemy.exc import SQLAlchemyError

from backend.app.db.session import SessionLocal
from backend.app.models import DocumentChunk
from backend.app.rag.embedder import create_embedding


STOPWORDS = {
    "about",
    "that",
    "the",
    "this",
    "what",
    "when",
    "where",
    "which",
    "with",
    "from",
    "does",
    "have",
    "hotel",
    "policy",
    "please",
    "tell",
    "show",
}


def _query_terms(query: str) -> list[str]:
    words = re.findall(r"[a-z0-9]+", query.lower())
    return [word for word in words if len(word) >= 4 and word not in STOPWORDS]


def _keyword_score(content: str, source: str, terms: list[str]) -> int:
    text = f"{source} {content}".lower()
    return sum(1 for term in terms if term in text)


def search_chunks(query: str, top_k: int = 3, hotel_id: int | None = None) -> list[dict]:
    """Find the closest document chunks using pgvector cosine distance."""
    if not query or not query.strip():
        return []

    query_embedding = create_embedding(query)
    distance = DocumentChunk.embedding.cosine_distance(query_embedding)
    terms = _query_terms(query)
    candidate_limit = max(top_k * 10, 30)

    try:
        with SessionLocal() as db:
            chunk_query = db.query(DocumentChunk, distance.label("distance"))
            if hotel_id is not None:
                chunk_query = chunk_query.filter(DocumentChunk.hotel_id == hotel_id)

            rows = chunk_query.order_by(distance).limit(candidate_limit).all()
    except SQLAlchemyError as exc:
        raise RuntimeError("Vector search failed") from exc

    ranked_chunks = []
    seen_content = set()

    for chunk, score in rows:
        normalized_content = re.sub(r"\s+", " ", chunk.content).strip().lower()
        if normalized_content in seen_content:
            continue
        seen_content.add(normalized_content)

        raw_distance = float(score)
        keyword_score = _keyword_score(chunk.content, chunk.source, terms)
        keyword_boost = 0.18 * keyword_score
        ranked_chunks.append(
            {
                "rank_score": raw_distance - keyword_boost,
                "keyword_score": keyword_score,
                "content": chunk.content,
                "source": chunk.source,
                "hotel_id": chunk.hotel_id,
                "document_id": chunk.document_id,
                "distance": raw_distance,
                "similarity": 1 - raw_distance, #jitni kam distance utni zyada similarity, so we subtract distance from 1 to get similarity
            }
        )

    if terms and any(chunk["keyword_score"] > 0 for chunk in ranked_chunks):
        ranked_chunks = [
            chunk for chunk in ranked_chunks
            if chunk["keyword_score"] > 0
        ]

    ranked_chunks.sort(key=lambda chunk: chunk["rank_score"])

    return [
        {
            "content": chunk["content"],
            "source": chunk["source"],
            "hotel_id": chunk["hotel_id"],
            "document_id": chunk["document_id"],
            "distance": chunk["distance"],
            "similarity": chunk["similarity"],
        }
        for chunk in ranked_chunks[:top_k]
    ]
# 30 chunks retrive and also cosine distance
#chunks and then keybord matching
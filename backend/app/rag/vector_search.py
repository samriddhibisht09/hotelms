import re

from sqlalchemy import or_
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


MIN_SIMILARITY = 0.30


def search_chunks(query: str, top_k: int = 4, hotel_id: int | None = None, min_similarity: float = MIN_SIMILARITY) -> list[dict]:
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
                chunk_query = chunk_query.filter(or_(DocumentChunk.hotel_id == hotel_id, DocumentChunk.hotel_id.is_(None)))
            else:
                chunk_query = chunk_query.filter(DocumentChunk.hotel_id.is_(None))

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
        similarity = max(-1.0, min(1.0, 1 - raw_distance))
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
                "document_type": chunk.document_type,
                "policy_category": chunk.policy_category,
                "section_heading": chunk.section_heading,
                "distance": raw_distance,
                "similarity": similarity,
            }
        )

    ranked_chunks = [
        chunk for chunk in ranked_chunks
        if chunk["similarity"] >= min_similarity and (not terms or chunk["keyword_score"] > 0 or chunk["similarity"] >= min_similarity + 0.12)
    ]

    ranked_chunks.sort(key=lambda chunk: chunk["rank_score"])

    return [
        {
            "content": chunk["content"],
            "source": chunk["source"],
            "hotel_id": chunk["hotel_id"],
            "document_id": chunk["document_id"],
            "document_type": chunk["document_type"],
            "policy_category": chunk["policy_category"],
            "section_heading": chunk["section_heading"],
            "distance": chunk["distance"],
            "similarity": chunk["similarity"],
        }
        for chunk in ranked_chunks[:top_k]
    ]
# 30 chunks retrive and also cosine distance
#chunks and then keybord matching

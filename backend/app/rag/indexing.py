from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.app.models import DocumentChunk
from backend.app.rag.chunker import chunk_text
from backend.app.rag.cleaner import clean_text
from backend.app.rag.embedder import create_embedding


def index_text(db: Session, source: str, text: str) -> int:
    """Chunk and index text into pgvector, skipping duplicate chunks."""
    cleaned_text = clean_text(text)
    indexed_count = 0

    for chunk in chunk_text(cleaned_text):
        exists = (
            db.query(DocumentChunk.id)
            .filter(
                DocumentChunk.source == source,
                DocumentChunk.content == chunk,
            )
            .first()
        )

        if exists:
            continue

        db.add(
            DocumentChunk(
                source=source,
                content=chunk,
                embedding=create_embedding(chunk),
            )
        )

        try:
            db.commit()
            indexed_count += 1
        except IntegrityError:
            db.rollback() #no change in db even if it fails and the document is still uploaded 

    return indexed_count 

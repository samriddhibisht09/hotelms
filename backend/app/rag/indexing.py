from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.app.models import DocumentChunk
from backend.app.rag.chunker import chunk_text
from backend.app.rag.cleaner import clean_text
from backend.app.rag.embedder import create_embedding


def index_text(
    db: Session,
    source: str,
    text: str,
    hotel_id: int | None = None,
    document_id: int | None = None,
) -> int:
    """Chunk and index text into pgvector, skipping duplicate chunks."""
    cleaned_text = clean_text(text)
    indexed_count = 0

    for chunk in chunk_text(cleaned_text):
        existing_chunk = (
            db.query(DocumentChunk)
            .filter(
                DocumentChunk.source == source,
                DocumentChunk.content == chunk,
            )
            .first()
        )

        if existing_chunk:
            changed = False
            if hotel_id is not None and existing_chunk.hotel_id != hotel_id:
                existing_chunk.hotel_id = hotel_id
                changed = True
            if document_id is not None and existing_chunk.document_id != document_id:
                existing_chunk.document_id = document_id
                changed = True
            if changed:
                db.commit()
            continue

        db.add(
            DocumentChunk(
                hotel_id=hotel_id,
                document_id=document_id,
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

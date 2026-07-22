import hashlib 
import re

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
    document_type: str | None = None,
    policy_category: str | None = None,
    replace_existing: bool = False,
) -> int:
    """Chunk and index text into pgvector, skipping duplicate chunks."""
    cleaned_text = clean_text(text)
    indexed_count = 0

    if replace_existing:
        existing_query = db.query(DocumentChunk).filter(DocumentChunk.source == source)
        if document_id is not None:
            existing_query = existing_query.filter(DocumentChunk.document_id == document_id)
        elif hotel_id is not None:
            existing_query = existing_query.filter(DocumentChunk.hotel_id == hotel_id)
        existing_query.delete(synchronize_session=False)
        db.commit()

    for chunk in chunk_text(cleaned_text):
        content_hash = hashlib.sha256(chunk.encode("utf-8")).hexdigest()
        heading_match = re.match(r"^#{1,6}\s+([^\n]{3,120})(?:\n|$)", chunk)
        section_heading = heading_match.group(1).strip() if heading_match else None
        existing_chunk = (
            db.query(DocumentChunk)
            .filter(
                DocumentChunk.source == source,
                DocumentChunk.content_hash == content_hash,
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
            for field, value in (("document_type", document_type), ("policy_category", policy_category), ("section_heading", section_heading)):
                if value is not None and getattr(existing_chunk, field) != value:
                    setattr(existing_chunk, field, value)
                    changed = True
            if changed:
                db.commit()
            continue

        db.add(
            DocumentChunk(
                hotel_id=hotel_id,
                document_id=document_id,
                source=source,
                document_type=document_type,
                policy_category=policy_category,
                section_heading=section_heading,
                content_hash=content_hash,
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

from pathlib import Path

from backend.app.db.session import SessionLocal
from backend.app.models import HotelDocument
from backend.app.rag.document_loader import load_documents, read_document_text
from backend.app.rag.indexing import index_text


KNOWLEDGE_DIR = Path(__file__).resolve().parents[1] / "knowledge"


def uploaded_document_source(document: HotelDocument) -> str:
    return f"hotel_document:{document.id}:{document.original_filename}"


def get_uploaded_document_text(document: HotelDocument) -> str | None:
    if document.extracted_text:
        return document.extracted_text

    file_path = Path(document.file_path)
    if not file_path.exists():
        return None

    text = read_document_text(file_path).strip()
    return text or None


def index_documents() -> None:
    """Load, chunk, embed, and store knowledge and uploaded documents."""
    documents = load_documents(str(KNOWLEDGE_DIR))

    with SessionLocal() as db:
        for document in documents:
            index_text(db, document["source"], document["text"], document_type="global_policy", policy_category="staynest", replace_existing=True)

        for hotel_document in db.query(HotelDocument).order_by(HotelDocument.id).all():
            text = get_uploaded_document_text(hotel_document)
            if not text:
                continue

            if not hotel_document.extracted_text:
                hotel_document.extracted_text = text
                db.commit()

            index_text(
                db,
                uploaded_document_source(hotel_document),
                text,
                hotel_id=hotel_document.hotel_id,
                document_id=hotel_document.id,
                document_type=hotel_document.document_type,
                policy_category=hotel_document.document_type,
                replace_existing=True,
            )

    print("Documents indexed successfully")


if __name__ == "__main__":
    index_documents()

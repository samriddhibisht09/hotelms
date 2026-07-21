import base64
import binascii
import os #file deletion 
import re
from pathlib import Path
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from backend.app.core.config import UPLOAD_DIR
from backend.app.core.security import get_current_active_user
from backend.app.db.session import get_db
from backend.app.models import DocumentChunk, Hotel, HotelDocument, User
from backend.app.rag.index_documents import uploaded_document_source
from backend.app.rag.indexing import index_text
from backend.app.schemas import HotelDocumentCreate, HotelDocumentOut

router = APIRouter()

ALLOWED_EXTENSIONS = {".pdf", ".txt", ".md", ".doc", ".docx", ".csv", ".json"}
TEXT_EXTENSIONS = {".txt", ".md", ".csv", ".json"}
MAX_DOCUMENT_BYTES = 10 * 1024 * 1024


def ensure_hotel_document_access(hotel: Hotel | None, user: User) -> None:
    if not hotel or not hotel.is_active:
        raise HTTPException(status_code=404, detail="Hotel not found")
    if hotel.owner_id != user.id and user.role != "admin":
        raise HTTPException(status_code=403, detail="Not authorized")


def safe_filename(filename: str) -> str:
    name = Path(filename).name.strip()
    return re.sub(r"[^A-Za-z0-9._-]", "_", name) or "document" #so any special string would be replaced with underscore and the filename would be safe to use


def decode_document(file_data: str) -> bytes:
    if "," in file_data:
        file_data = file_data.split(",", 1)[1]

    try:
        return base64.b64decode(file_data, validate=True)
    except (binascii.Error, ValueError):
        raise HTTPException(status_code=400, detail="Invalid document data")


def extract_text_for_rag(file_bytes: bytes, extension: str, content_type: str) -> str | None:
    if extension in TEXT_EXTENSIONS or content_type.startswith("text/"):
        return file_bytes.decode("utf-8", errors="ignore").strip() or None

    if extension == ".pdf":
        try:
            from io import BytesIO

            from pypdf import PdfReader

            reader = PdfReader(BytesIO(file_bytes))
            text = "\n".join(page.extract_text() or "" for page in reader.pages)
            return text.strip() or None
        except Exception:
            return None

    if extension == ".docx":
        try:
            from io import BytesIO

            from docx import Document

            document = Document(BytesIO(file_bytes))
            text = "\n".join(paragraph.text for paragraph in document.paragraphs)
            return text.strip() or None
        except Exception:
            return None

    return None


@router.post("/hotels/{hotel_id}/documents", response_model=HotelDocumentOut)
def upload_hotel_document(
    hotel_id: int,
    payload: HotelDocumentCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    hotel = db.query(Hotel).filter(Hotel.id == hotel_id).first()
    ensure_hotel_document_access(hotel, current_user)

    original_filename = safe_filename(payload.original_filename)
    extension = Path(original_filename).suffix.lower()

    if extension not in ALLOWED_EXTENSIONS:
        raise HTTPException(status_code=400, detail="Unsupported document type")

    file_bytes = decode_document(payload.file_data)
    if not file_bytes:
        raise HTTPException(status_code=400, detail="Document cannot be empty")
    if len(file_bytes) > MAX_DOCUMENT_BYTES:
        raise HTTPException(status_code=400, detail="Document must be 10 MB or smaller")

    hotel_upload_dir = Path(UPLOAD_DIR) / "hotel-documents" / str(hotel_id)
    hotel_upload_dir.mkdir(parents=True, exist_ok=True)

    stored_filename = f"{uuid4().hex}{extension}"
    file_path = hotel_upload_dir / stored_filename
    file_path.write_bytes(file_bytes)

    document = HotelDocument(
        hotel_id=hotel_id,
        uploaded_by_id=current_user.id,
        title=payload.title.strip(),
        document_type=payload.document_type.strip(),
        original_filename=original_filename,
        stored_filename=stored_filename,
        file_path=str(file_path),
        content_type=payload.content_type,
        file_size=len(file_bytes),
        description=payload.description,
        extracted_text=extract_text_for_rag(file_bytes, extension, payload.content_type),
    )
    db.add(document)
    db.commit()
    db.refresh(document)

    if document.extracted_text:
        try:
            index_text(
                db,
                uploaded_document_source(document),
                document.extracted_text,
                hotel_id=document.hotel_id,
                document_id=document.id,
                document_type=document.document_type,
                policy_category=document.document_type,
            )
        except Exception:
            # Upload should still succeed even if indexing temporarily fails.
            db.rollback() #no changes in the database if indexing fails, but the document is still uploaded successfully

    return document


@router.get("/hotels/{hotel_id}/documents", response_model=list[HotelDocumentOut])
def get_hotel_documents(
    hotel_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    hotel = db.query(Hotel).filter(Hotel.id == hotel_id).first()
    ensure_hotel_document_access(hotel, current_user)

    return (
        db.query(HotelDocument)
        .filter(HotelDocument.hotel_id == hotel_id)
        .order_by(HotelDocument.created_at.desc())
        .all()
    )


@router.get("/hotels/{hotel_id}/documents/{document_id}/download")
def download_hotel_document(
    hotel_id: int,
    document_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    hotel = db.query(Hotel).filter(Hotel.id == hotel_id).first()
    ensure_hotel_document_access(hotel, current_user)

    document = db.query(HotelDocument).filter(
        HotelDocument.id == document_id,
        HotelDocument.hotel_id == hotel_id,
    ).first()
    if not document:
        raise HTTPException(status_code=404, detail="Document not found")

    if not os.path.exists(document.file_path):
        raise HTTPException(status_code=404, detail="Document file not found")

    return FileResponse(
        document.file_path,
        media_type=document.content_type,
        filename=document.original_filename,
    )


@router.delete("/hotels/{hotel_id}/documents/{document_id}")
def delete_hotel_document(
    hotel_id: int,
    document_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    hotel = db.query(Hotel).filter(Hotel.id == hotel_id).first()
    ensure_hotel_document_access(hotel, current_user)

    document = db.query(HotelDocument).filter(
        HotelDocument.id == document_id,
        HotelDocument.hotel_id == hotel_id,
    ).first()
    if not document:
        raise HTTPException(status_code=404, detail="Document not found")

    if os.path.exists(document.file_path):
        os.remove(document.file_path)

    db.query(DocumentChunk).filter(
        DocumentChunk.source == uploaded_document_source(document)
    ).delete(synchronize_session=False)
    db.delete(document)
    db.commit()
    return {"message": "Document deleted successfully"}

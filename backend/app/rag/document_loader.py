from pathlib import Path


SUPPORTED_EXTENSIONS = {".txt", ".md", ".csv", ".json", ".pdf", ".docx"}


def read_document_text(file_path: Path) -> str:
    if file_path.suffix.lower() in {".txt", ".md", ".csv", ".json"}:
        return file_path.read_text(encoding="utf-8", errors="ignore")

    if file_path.suffix.lower() == ".pdf":
        from pypdf import PdfReader

        reader = PdfReader(str(file_path))
        return "\n".join(page.extract_text() or "" for page in reader.pages)

    if file_path.suffix.lower() == ".docx":
        from docx import Document

        document = Document(str(file_path))
        return "\n".join(paragraph.text for paragraph in document.paragraphs)

    return ""


def load_documents(folder_path: str) -> list[dict]:
    """Load supported knowledge documents from a folder."""
    folder = Path(folder_path)

    if not folder.exists():
        return []

    documents = []
    for file_path in sorted(folder.iterdir()):
        if file_path.is_file() and file_path.suffix.lower() in SUPPORTED_EXTENSIONS:
            text = read_document_text(file_path).strip()
            if not text:
                continue

            documents.append(
                {
                    "source": file_path.name,
                    "text": text,
                }
            )

    return documents

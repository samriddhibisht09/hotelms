def clean_text(text: str) -> str:
    """Remove repeated whitespace and blank lines while keeping readable paragraphs."""
    lines = [" ".join(line.split()) for line in text.splitlines()]
    return "\n".join(line for line in lines if line).strip()

def clean_text(text: str) -> str:
    """Normalize whitespace while preserving paragraph and Markdown section breaks."""
    cleaned_lines: list[str] = []
    previous_blank = False
    for raw_line in text.splitlines():
        line = " ".join(raw_line.split())
        if not line:
            if cleaned_lines and not previous_blank:
                cleaned_lines.append("")
            previous_blank = True
            continue
        cleaned_lines.append(line)
        previous_blank = False
    return "\n".join(cleaned_lines).strip()

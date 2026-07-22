import re #search, manipulate texts 


def chunk_text(text: str, chunk_size: int = 900, overlap: int = 120) -> list[str]:
    """Create section-aware chunks using complete paragraphs and sentences."""
    if chunk_size <= 0:
        raise ValueError("chunk_size must be greater than 0")

    if overlap < 0:
        raise ValueError("overlap cannot be negative")

    if overlap >= chunk_size:
        raise ValueError("overlap must be smaller than chunk_size")

    text = text.strip()
    if not text:
        return []

    section_pattern = re.compile(r"(?m)^(#{1,6}\s+[^\n]+)\s*$")
    matches = list(section_pattern.finditer(text))
    sections: list[tuple[str | None, str]] = []
    if not matches:
        sections.append((None, text))
    else:
        prefix = text[: matches[0].start()].strip()
        if prefix:
            sections.append((None, prefix))
        for index, match in enumerate(matches):
            body_start = match.end()
            body_end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
            sections.append((match.group(1).strip(), text[body_start:body_end].strip()))

    chunks: list[str] = []
    for heading, body in sections:
        prefix = f"{heading}\n" if heading else ""
        body_limit = max(chunk_size - len(prefix), 80)
        paragraphs = [paragraph.strip() for paragraph in re.split(r"\n\s*\n", body) if paragraph.strip()]
        units: list[str] = []
        for paragraph in paragraphs:
            sentences = [sentence.strip() for sentence in re.split(r"(?<=[.!?])\s+(?=[A-Z])", paragraph) if sentence.strip()]
            units.extend(sentences or [paragraph])

        current_units: list[str] = []
        for unit in units:
            if len(unit) > body_limit:
                if current_units:
                    chunks.append(f"{prefix}{' '.join(current_units)}".strip())
                    current_units = []
                words = unit.split()
                piece: list[str] = []
                for word in words:
                    candidate = " ".join(piece + [word])
                    if piece and len(candidate) > body_limit:
                        chunks.append(f"{prefix}{' '.join(piece)}".strip())
                        piece = []
                    piece.append(word)
                if piece:
                    current_units = [" ".join(piece)]
                continue

            candidate = " ".join(current_units + [unit])
            if current_units and len(candidate) > body_limit:
                chunks.append(f"{prefix}{' '.join(current_units)}".strip())
                carry: list[str] = []
                carry_length = 0
                for previous in reversed(current_units):
                    if carry and carry_length + len(previous) + 1 > overlap:
                        break
                    carry.insert(0, previous) #in this you insert the previous sentence at the beginning of the carry list, so that you can keep track of the sentences that you want to carry over to the next chunk alsdo 0 is starting of the list
                    carry_length += len(previous) + 1
                current_units = carry + [unit]
            else:
                current_units.append(unit)

        if current_units:
            chunks.append(f"{prefix}{' '.join(current_units)}".strip())
        elif heading:
            chunks.append(heading)

    return [chunk for chunk in chunks if chunk]

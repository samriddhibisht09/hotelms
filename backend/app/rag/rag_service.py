from backend.app.db.session import SessionLocal
from backend.app.models import Hotel
from backend.app.rag.vector_search import search_chunks
from backend.app.services.groq_service import ask_groq 


FALLBACK_ANSWER = "I don't have enough information about that yet."


def _clean_history(history: list[dict] | None, max_messages: int = 6) -> list[dict]:  #last 6 messages in the history 
    if not history:
        return []

    cleaned = []
    for message in history[-max_messages:]:
        role = str(message.get("role", "")).strip().lower()
        content = str(message.get("content", "")).strip()
        if role in {"user", "assistant"} and content:
            cleaned.append({"role": role, "content": content[:600]})
    return cleaned


def _retrieval_query(question: str, history: list[dict]) -> str:
    user_context = " ".join(
        message["content"]
        for message in history[-4:]
        if message["role"] == "user"
    )
    return f"{user_context} {question}".strip()


def _history_text(history: list[dict]) -> str:
    if not history:
        return "No previous conversation."

    return "\n".join(
        f"{message['role'].title()}: {message['content']}"
        for message in history
    )


def _resolve_explicit_hotel_id(question: str, history: list[dict]) -> int | None:
    search_text = " ".join(
        [question] + [
            message["content"]
            for message in history[-4:]
            if message["role"] == "user"
        ]
    ).lower()

    with SessionLocal() as db:
        hotels = (
            db.query(Hotel.id, Hotel.name)
            .filter(Hotel.is_active.is_(True))
            .all()
        )

    matches = [
        (hotel_id, name)
        for hotel_id, name in hotels
        if name and name.lower() in search_text
    ]

    if not matches:
        return None

    matches.sort(key=lambda match: len(match[1]), reverse=True)
    return matches[0][0]


def get_rag_answer(question: str, hotel_id: int | None = None, history: list[dict] | None = None) -> str:
    """Retrieve relevant knowledge chunks and ask Groq to answer from them only."""
    cleaned_history = _clean_history(history)
    resolved_hotel_id = hotel_id or _resolve_explicit_hotel_id(question, cleaned_history)

    if resolved_hotel_id is None:
        return FALLBACK_ANSWER

    chunks = search_chunks(_retrieval_query(question, cleaned_history), hotel_id=resolved_hotel_id)

    if not chunks:
        return FALLBACK_ANSWER

    context = "\n\n".join(
        f"Source: {chunk['source']}\n{chunk['content']}"
        for chunk in chunks
    )

    prompt = f"""You are StayNest's AI assistant.
Answer the user's question using ONLY the context below.
If a hotel-specific context is provided, answer only for that hotel.
Use the conversation history only to understand follow-up questions. Do not answer from history unless the retrieved context supports it.
If the retrieved context is unrelated to the user's latest question, say:
"{FALLBACK_ANSWER}"
If the answer is not found in the context, say:
"{FALLBACK_ANSWER}"
Keep the answer clear and easy to read.
Use plain text only, with 3 to 6 short bullet points when useful.
Do not use markdown formatting such as **bold**.

Conversation history:
{_history_text(cleaned_history)}

Context:
{context}

Latest question:
{question}

Answer:"""

    return ask_groq(prompt)

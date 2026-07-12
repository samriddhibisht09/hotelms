from backend.app.rag.vector_search import search_chunks
from backend.app.services.groq_service import ask_groq


FALLBACK_ANSWER = "I don't have enough information about that yet."


def get_rag_answer(question: str) -> str:
    """Retrieve relevant knowledge chunks and ask Groq to answer from them only."""
    chunks = search_chunks(question)

    if not chunks:
        return FALLBACK_ANSWER

    context = "\n\n".join(
        f"Source: {chunk['source']}\n{chunk['content']}"
        for chunk in chunks
    )

    prompt = f"""You are StayNest's AI assistant.
Answer the user's question using ONLY the context below.
If the answer is not found in the context, say:
"{FALLBACK_ANSWER}"
Keep the answer clear and easy to read.
Use plain text only, with 3 to 6 short bullet points when useful.
Do not use markdown formatting such as **bold**.

Context:
{context}

Question:
{question}

Answer:"""

    return ask_groq(prompt)

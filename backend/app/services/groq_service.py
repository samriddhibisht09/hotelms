from backend.app.core.config import GROQ_API_KEY, GROQ_MODEL


DEFAULT_SYSTEM_PROMPT = "You are StayNest's AI assistant. Answer only from the provided context."


def _get_groq_client():
    if not GROQ_API_KEY:
        raise RuntimeError("GROQ_API_KEY is not configured")

    try:
        from groq import Groq
    except ImportError as exc:
        raise RuntimeError("groq is not installed") from exc

    return Groq(api_key=GROQ_API_KEY)


def ask_groq(prompt: str, system_prompt: str | None = None, temperature: float = 0.2) -> str:
    if not prompt or not prompt.strip():
        raise ValueError("Prompt cannot be empty")

    try:
        client = _get_groq_client()
        response = client.chat.completions.create(
            model=GROQ_MODEL,
            messages=[
                {
                    "role": "system",
                    "content": system_prompt or DEFAULT_SYSTEM_PROMPT,
                },
                {"role": "user", "content": prompt.strip()},
            ],
            temperature=temperature,
        )
        answer = response.choices[0].message.content
        if not answer:
            raise RuntimeError("Groq returned an empty response")
        return answer.strip()
    except ValueError:
        raise
    except RuntimeError:
        raise
    except Exception as exc:
        raise RuntimeError(f"Groq request failed: {exc}") from exc

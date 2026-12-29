import asyncio
import os
import time
from groq import Groq
from dotenv import load_dotenv

# Explicitly load the root project .env
_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
load_dotenv(os.path.join(_root, ".env"), override=False)

# ── Shared singleton client (avoids creating 5 separate HTTP pools) ──
_shared_client: "GroqClient | None" = None


def get_shared_client() -> "GroqClient":
    """Return (or create) a single shared GroqClient instance."""
    global _shared_client
    if _shared_client is None:
        _shared_client = GroqClient()
    return _shared_client


class GroqClient:
    def __init__(self):
        self.api_key = os.getenv("GROQ_API_KEY")
        if not self.api_key:
            raise ValueError("GROQ_API_KEY not found in .env file")
        self.client = Groq(api_key=self.api_key)
        self.default_model = os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile")
        # Faster model for lightweight tasks (planning, short prompts)
        self.fast_model = os.getenv("GROQ_FAST_MODEL", self.default_model)

    def generate(
        self,
        prompt: str,
        system_message: str = "You are ResearchPilot AI.",
        *,
        model: str | None = None,
        max_tokens: int | None = None,
    ):
        """Synchronous generation with brief rate-limit retry."""
        chosen_model = model or self.default_model
        last_exc: Exception | None = None
        for attempt in range(3):
            try:
                chat_completion = self.client.chat.completions.create(
                    messages=[
                        {"role": "system", "content": system_message},
                        {"role": "user", "content": prompt},
                    ],
                    model=chosen_model,
                    **({"max_tokens": max_tokens} if max_tokens else {}),
                )
                return chat_completion.choices[0].message.content
            except Exception as exc:
                last_exc = exc
                msg = str(exc).lower()
                if ("rate_limit" in msg or "429" in msg) and attempt < 2:
                    time.sleep(2.5 * (attempt + 1))
                    continue
                raise
        assert last_exc is not None
        raise last_exc

    async def agenerate(
        self,
        prompt: str,
        system_message: str = "You are ResearchPilot AI.",
        *,
        model: str | None = None,
        max_tokens: int | None = None,
    ):
        """Async wrapper — runs the blocking Groq call in a thread so it
        doesn't block the event loop or other concurrent agents."""
        return await asyncio.to_thread(
            self.generate, prompt, system_message, model=model, max_tokens=max_tokens
        )
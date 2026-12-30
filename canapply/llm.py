"""One small door to Groq. Every caller gets text, or None when the model can't be used."""
import logging
import os

from groq import Groq

from .limits import PerMinute

log = logging.getLogger(__name__)
DEFAULT_MODEL = "openai/gpt-oss-120b"


class LLM:
    def __init__(self, client=None, model: str = DEFAULT_MODEL, calls_per_minute: int = 20):
        self.client, self.model = client, model
        self._limit = PerMinute(calls_per_minute)  # Visitors must not be able to use up the API key.

    @classmethod
    def from_env(cls) -> "LLM":
        key = os.getenv("GROQ_API_KEY")
        return cls(Groq(api_key=key, timeout=30) if key else None, os.getenv("GROQ_MODEL") or DEFAULT_MODEL)

    def ask(self, system: str, user: str, as_json: bool = False) -> str | None:
        if self.client is None or not self._limit.allow():
            return None
        options = {"response_format": {"type": "json_object"}} if as_json else {}
        if "gpt-oss" in self.model:
            options["reasoning_effort"] = "low"
        try:
            reply = self.client.chat.completions.create(
                model=self.model, temperature=0, max_completion_tokens=1500,
                messages=[{"role": "system", "content": system}, {"role": "user", "content": user}], **options)
            return (reply.choices[0].message.content or "").strip() or None
        except Exception:  # The app has a fallback for every use, so a Groq problem must not break the page.
            log.exception("Groq request failed")
            return None

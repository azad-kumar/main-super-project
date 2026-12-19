"""
POST /api/chat - AI assistant for the credit analyst.

Takes the current loan-evaluation result (or a free-text question about the
portfolio) and returns a grounded analyst answer. Works with or without an
LLM key: with INCEPTION_API_KEY set it uses Inception Labs mercury-3; without
it, it falls back to a deterministic template so the UI always renders.
"""
from fastapi import APIRouter
from pydantic import BaseModel

import llm

router = APIRouter(prefix="/api/chat")

SYSTEM_PROMPT = (
    "You are a senior credit analyst at a global bank. You help staff interpret "
    "loan-risk model outputs and portfolio health. Be concise (<= 4 short bullets "
    "or 2 short paragraphs), cite the numbers you're given, and always add a one-line "
    "caution about model limits when giving a recommendation."
)


class ChatRequest(BaseModel):
    question: str
    context: dict | None = None  # e.g. a /api/loan/evaluate result


@router.post("")
def chat(body: ChatRequest) -> dict:
    if llm.available():
        try:
            prompt = body.question
            if body.context:
                prompt = (
                    "Context (JSON):\n"
                    + str(body.context)
                    + "\n\nAnalyst question: " + body.question
                )
            answer = llm.ask(prompt, system=SYSTEM_PROMPT)
            return {"answer": answer, "engine": "llm"}
        except Exception as exc:  # noqa: BLE001
            return _template_fallback(body.question, body.context, f"LLM unavailable: {exc}")
    return _template_fallback(body.question, body.context, "No LLM key configured")


def _template_fallback(question: str, context: dict | None, note: str) -> dict:
    """Deterministic fallback so the chat panel is never blank."""
    if context and "decision" in context:
        p = context.get("default_probability")
        amt = context.get("recommended_amount")
        rate = context.get("recommended_rate")
        answer = (
            f"Model default probability: {p}. Decision: {context.get('decision')} "
            f"(risk class {context.get('risk_class')}). "
            f"Recommended amount: {amt}, rate: {rate}%/yr. "
            f"Key drivers: {', '.join(f['feature'] for f in context.get('top_factors', [])[:4])}. "
            f"(Template answer - {note})"
        )
        return {"answer": answer, "engine": "template"}
    return {
        "answer": (
            f"I can't answer '{question}' without the configured LLM. Set "
            "INCEPTION_API_KEY in backend/.env to enable the credit-analyst assistant."
        ),
        "engine": "template",
    }

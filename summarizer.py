import os

from sarvamai import SarvamAI

PROMPT_TEMPLATE = """You are an AI meeting assistant.

Given the following transcript, generate structured notes:

1. Summary (short paragraph)
2. Key Points (bullet list)
3. Action Items (bullet list, include owner if mentioned)
4. Decisions Made (if any)

Transcript:
{transcript}"""


def summarize_transcript(transcript: str, *, api_key: str | None = None) -> dict:
    """Summarize transcript (default: sarvam-105b)."""
    key = (api_key or "").strip() or os.environ.get(
        "SARVAM_API_KEY", "").strip()
    if not key:
        return {"summary_text": "⚠️ Sarvam API key not set (SARVAM_API_KEY)"}

    model = os.environ.get(
        "SARVAM_LLM_MODEL", "sarvam-105b").strip() or "sarvam-105b"
    prompt = PROMPT_TEMPLATE.format(transcript=transcript)

    try:
        client = SarvamAI(api_subscription_key=key)
        response = client.chat.completions(
            model=model,
            messages=[{"role": "user", "content": prompt}],
            temperature=0.4,
            top_p=1,
            max_tokens=4096,
        )
        choice = response.choices[0] if response.choices else None
        content = getattr(getattr(choice, "message", None),
                          "content", None) if choice else None
        if not content and isinstance(response, dict):
            choices = response.get("choices") or []
            if choices:
                msg = choices[0].get("message") or {}
                content = msg.get("content")
        text = (content or "").strip()
        if not text:
            return {"summary_text": "⚠️ Sarvam LLM returned empty content"}
        return {"summary_text": text}
    except Exception as e:
        return {"summary_text": f"⚠️ Sarvam LLM failed: {e}"}

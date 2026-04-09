from google import genai
import os


# client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))

PROMPT_TEMPLATE = """
You are an AI meeting assistant.

Given the following transcript, generate structured notes:

1. Summary (short paragraph)
2. Key Points (bullet list)
3. Action Items (bullet list, include owner if mentioned)
4. Decisions Made (if any)

Transcript:
{transcript}
"""
def summarize_transcript(transcript: str) -> dict:
    api_key = os.getenv("GEMINI_API_KEY")

    if not api_key:
        return {"summary_text": "⚠️ Gemini API key not set"}

    try:
        client = genai.Client(api_key=api_key)

        prompt = PROMPT_TEMPLATE.format(transcript=transcript)
        preferred_model = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
        fallback_models = [preferred_model, "gemini-2.0-flash", "gemini-2.0-flash-001"]
        response = None
        last_error = None
        for model_name in fallback_models:
            try:
                response = client.models.generate_content(
                    model=model_name,
                    contents=prompt,
                )
                break
            except Exception as model_error:
                last_error = model_error
                continue
        if response is None:
            raise last_error if last_error else RuntimeError("No Gemini model available")

        return {
            "summary_text": response.text
        }

    except Exception as e:
        return {
            "summary_text": f"⚠️ Gemini failed: {str(e)}"
        }

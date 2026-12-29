"""Local model wording around an immutable, backend-verified outcome."""
import json
import re
import urllib.request

OUTCOME = "{{outcome}}"
# Generated framing must not introduce operational claims or numeric facts.
# Business facts are inserted by Python into the mandatory outcome placeholder.
BUSINESS_CLAIM = re.compile(
    r"[\d฿$€%]|\b(?:available|unavailable|availability|approv\w*|reject\w*|"
    r"pending|sent|reserv\w*|book\w*|confirm\w*|guarantee\w*|discount\w*|"
    r"price\w*|pricing|rate|rates|vat|baht|thb|free|paid|payment|quot\w*)\b|"
    r"(?:อนุมัติ|ยืนยัน|จอง|ว่าง|ราคา|ส่วนลด|ฟรี|บาท|ภาษี)", re.IGNORECASE)


def generate_reply(result, model="gemma4:e2b", ollama_url="http://127.0.0.1:11434",
                   language="English"):
    """Return reply plus source; failures preserve the authoritative outcome.

    Only the public result is supplied by the caller. Never pass a staff quote,
    sender identity or raw customer instructions into response generation.
    """
    fallback = {**result, "reply_source": "fallback"}
    context = {"status": result["status"], "verified_outcome": result["reply"],
               "language": language}
    payload = {
        "model": model, "stream": False, "format": "json", "think": False,
        "options": {"temperature": 0.3, "num_predict": 256},
        "messages": [
            {"role": "system", "content": (
                "Write a warm, concise customer reply for a rental assistant. "
                "Return JSON with a single string field reply. Include the literal "
                "placeholder {{outcome}} exactly once: the application will replace it "
                "with the verified outcome. Add a short natural greeting and/or helpful "
                "closing in the requested language. Do not rewrite or repeat the outcome. "
                "Outside the placeholder, do not state business facts, amounts, numbers, "
                "prices, availability, quotation status, approvals, reservations, discounts "
                "or commitments. Do not invent actions or say anything is guaranteed. "
                "No markdown, links or additional placeholders. Example: "
                '{"reply":"Thanks for sharing your plans! {{outcome}} '
                'Let me know if you would like to explore a different option."}')},
            {"role": "user", "content": json.dumps(context, ensure_ascii=False)},
        ],
    }
    try:
        request = urllib.request.Request(ollama_url + "/api/chat", json.dumps(payload).encode(),
                                         {"Content-Type": "application/json"})
        with urllib.request.urlopen(request, timeout=20) as response:
            envelope = json.load(response)
        draft = json.loads(envelope["message"]["content"])["reply"]
        if not isinstance(draft, str) or not 1 <= len(draft) <= 1200 or draft.count(OUTCOME) != 1:
            return fallback
        framing = draft.replace(OUTCOME, "").strip()
        if (not framing or BUSINESS_CLAIM.search(framing)
                or any(c in framing for c in "{}<>")
                or re.search(r"https?://|www\.", framing, re.IGNORECASE)):
            return fallback
        return {**result, "reply": draft.replace(OUTCOME, result["reply"]),
                "reply_source": "ollama", "reply_model": model}
    except (OSError, ValueError, TypeError, KeyError):
        return fallback

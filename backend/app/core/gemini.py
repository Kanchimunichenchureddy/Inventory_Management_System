"""Optional Gemini REST client for Assistant narratives and multimodal Invoice OCR."""

from __future__ import annotations

import base64
import json
import logging
import os
from typing import Any

import httpx
from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger(__name__)

GEMINI_API_BASE = "https://generativelanguage.googleapis.com/v1beta/models"
_PLACEHOLDER_KEYS = {"", "your-gemini-api-key", "replace-me"}

_MIME_BY_EXT = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".pdf": "application/pdf",
    ".txt": "text/plain",
    ".csv": "text/csv",
    ".json": "application/json",
}


def get_gemini_api_key() -> str:
    """Return configured Gemini API key from GEMINI_API_KEY or LLM_API_KEY."""
    load_dotenv()
    key = (os.getenv("GEMINI_API_KEY") or os.getenv("LLM_API_KEY") or "").strip()
    return "" if key in _PLACEHOLDER_KEYS else key


def is_gemini_enabled() -> bool:
    """Return True when Gemini provider is enabled and an API key is configured."""
    provider = os.getenv("LLM_PROVIDER", "gemini").strip().lower()
    if provider in {"none", "off", "disabled"}:
        return False
    return bool(get_gemini_api_key())


def guess_mime_type(filename: str) -> str:
    """Resolve MIME type from invoice filename extension."""
    lower = filename.lower()
    for ext, mime in _MIME_BY_EXT.items():
        if lower.endswith(ext):
            return mime
    return "application/octet-stream"


def _candidate_models() -> list[str]:
    primary = (os.getenv("GEMINI_MODEL") or os.getenv("LLM_MODEL") or "").strip()
    models: list[str] = []
    for m in (primary, "gemini-3.5-flash-lite", "gemini-flash-latest"):
        if m and m != "gemini" and m not in models:
            models.append(m)
    return models


def _post_generate_content(payload: dict[str, Any]) -> dict[str, Any] | None:
    """Call Gemini generateContent endpoint with automatic model fallback on 404."""
    api_key = get_gemini_api_key()
    if not api_key:
        return None
    timeout = float(os.getenv("GEMINI_TIMEOUT_SECONDS", "20"))
    for model in _candidate_models():
        url = f"{GEMINI_API_BASE}/{model}:generateContent"
        try:
            resp = httpx.post(
                url,
                headers={"x-goog-api-key": api_key, "Content-Type": "application/json"},
                json=payload,
                timeout=timeout,
            )
            if resp.status_code == 404:
                logger.warning("Gemini model '%s' returned 404; trying next fallback.", model)
                continue
            if resp.status_code >= 400:
                logger.warning("Gemini API HTTP %s: %s", resp.status_code, resp.text[:300])
                return None
            return resp.json()
        except httpx.HTTPError as exc:
            logger.warning("Gemini request failed (%s): %s", model, exc)
            return None
    return None


def _extract_text(data: dict[str, Any] | None) -> str | None:
    if not data:
        return None
    candidates = data.get("candidates") or []
    if not candidates:
        return None
    parts = (candidates[0].get("content") or {}).get("parts") or []
    texts = [p.get("text", "") for p in parts if isinstance(p, dict) and p.get("text")]
    combined = "\n".join(texts).strip()
    return combined or None


def generate_grounded_answer(
    prompt: str,
    store_context: dict[str, Any],
    role: str,
) -> str | None:
    """Use Gemini to summarize grounded store metrics without inventing any numbers."""
    if not is_gemini_enabled():
        return None

    system_text = (
        "You are ShopSight AI, a concise grocery retail operations assistant. "
        "Answer the user's question ONLY using the JSON facts provided in STORE_DATA. "
        f"The caller role is '{role}'. Never reveal or invent figures not present in STORE_DATA. "
        "CRITICAL: Every numeric value in your answer MUST match a number in STORE_DATA verbatim. "
        "Use hyphen bullets ('- ') instead of numbered lists (do NOT write '1.', '2.', etc.)."
    )
    user_text = (
        f"STORE_DATA:\n{json.dumps(store_context, default=str)}\n\n"
        f"USER_QUESTION:\n{prompt}"
    )
    payload = {
        "systemInstruction": {"parts": [{"text": system_text}]},
        "contents": [{"role": "user", "parts": [{"text": user_text}]}],
        "generationConfig": {"temperature": 0.2, "maxOutputTokens": 450},
    }
    return _extract_text(_post_generate_content(payload))


def extract_invoice_with_gemini(
    raw_bytes: bytes,
    filename: str,
) -> dict[str, Any] | None:
    """Use Gemini multimodal/JSON output to extract supplier, totals, and line items from an invoice."""
    if not is_gemini_enabled():
        return None

    mime = guess_mime_type(filename)
    instruction = (
        "Extract grocery wholesale invoice data into strict JSON with this exact shape: "
        '{"supplier_name": str, "invoice_number": str, "invoice_date": str|null, '
        '"subtotal": number|null, "tax_amount": number, "total_amount": number|null, '
        '"items": [{"raw_name": str, "sku": str|null, "quantity": int, '
        '"unit_cost": number, "line_total": number}]}. '
        "Return ONLY valid JSON and extract every line item accurately."
    )

    parts: list[dict[str, Any]] = [{"text": instruction}]
    if mime in {"text/plain", "text/csv", "application/json"}:
        parts.append({"text": raw_bytes.decode("utf-8", errors="replace")})
    else:
        parts.append({
            "inlineData": {
                "mimeType": mime,
                "data": base64.b64encode(raw_bytes).decode("ascii"),
            }
        })

    payload = {
        "contents": [{"role": "user", "parts": parts}],
        "generationConfig": {
            "temperature": 0.1,
            "responseMimeType": "application/json",
        },
    }
    text = _extract_text(_post_generate_content(payload))
    if not text:
        return None

    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.strip("`").removeprefix("json").strip()
    try:
        data = json.loads(cleaned)
    except json.JSONDecodeError:
        return None

    items = data.get("items") or []
    if not isinstance(items, list) or not items:
        return None

    return {
        "supplier_name": str(data.get("supplier_name") or "").strip(),
        "invoice_number": str(data.get("invoice_number") or "").strip(),
        "invoice_date": str(data.get("invoice_date") or "").strip() or None,
        "subtotal": data.get("subtotal"),
        "tax_amount": float(data.get("tax_amount") or 0.0),
        "total_amount": data.get("total_amount"),
        "items": items,
    }

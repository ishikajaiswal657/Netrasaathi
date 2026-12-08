"""
Shared language definitions and validation helpers for Netrasaathi backend.
Supports strictly the 7 approved languages and maps them to Tesseract OCR codes.
"""

from fastapi import HTTPException, status

SUPPORTED_LANGUAGES: tuple[dict[str, str], ...] = (
    {"code": "en-IN", "label": "English (India)", "tesseract": "eng", "prompt_name": "English (India)"},
    {"code": "hi-IN", "label": "Hindi", "tesseract": "hin", "prompt_name": "Hindi (हिन्दी, Devanagari script)"},
    {"code": "bn-IN", "label": "Bengali", "tesseract": "ben", "prompt_name": "Bengali (বাংলা, Bengali script)"},
    {"code": "ta-IN", "label": "Tamil", "tesseract": "tam", "prompt_name": "Tamil (தமிழ், Tamil script)"},
    {"code": "te-IN", "label": "Telugu", "tesseract": "tel", "prompt_name": "Telugu (తెలుగు, Telugu script)"},
    {"code": "mr-IN", "label": "Marathi", "tesseract": "mar", "prompt_name": "Marathi (मराठी, Devanagari script)"},
    {"code": "ml-IN", "label": "Malayalam", "tesseract": "mal", "prompt_name": "Malayalam (മലയാളം, Malayalam script)"},
)


def get_language_prompt_name(lang: str | None) -> str:
    """Returns a clear language and script description for AI prompts."""
    canonical = normalize_language_code(lang)
    for item in SUPPORTED_LANGUAGES:
        if item["code"] == canonical:
            return item["prompt_name"]
    return "English (India)"

SUPPORTED_LANGUAGE_CODES: tuple[str, ...] = tuple(item["code"] for item in SUPPORTED_LANGUAGES)

_ALIAS_TO_CANONICAL: dict[str, str] = {
    "en-in": "en-IN",
    "en": "en-IN",
    "hi-in": "hi-IN",
    "hi": "hi-IN",
    "bn-in": "bn-IN",
    "bn": "bn-IN",
    "ta-in": "ta-IN",
    "ta": "ta-IN",
    "te-in": "te-IN",
    "te": "te-IN",
    "mr-in": "mr-IN",
    "mr": "mr-IN",
    "ml-in": "ml-IN",
    "ml": "ml-IN",
}

_CANONICAL_TO_TESSERACT: dict[str, str] = {
    item["code"]: item["tesseract"] for item in SUPPORTED_LANGUAGES
}


def normalize_language_code(lang: str | None) -> str:
    """Normalizes a language code to one of the 7 supported canonical codes (defaults to en-IN)."""
    if not lang:
        return "en-IN"
    key = lang.strip().replace("_", "-").lower()
    return _ALIAS_TO_CANONICAL.get(key, "en-IN")


def validate_explanation_language(lang: str | None) -> str:
    """
    Validates an explanation language query against the 7 supported languages.
    Accepts canonical codes (e.g. 'hi-IN') and short 2-letter codes (e.g. 'hi'),
    while rejecting unsupported languages such as Spanish ('es', 'es-ES') or 'en-US'.
    """
    if not lang or not lang.strip():
        return "en-IN"
    cleaned = lang.strip().replace("_", "-")
    if cleaned.lower() in _ALIAS_TO_CANONICAL:
        return cleaned
    raise HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail=(
            f"Unsupported language '{lang}'. Supported languages: "
            + ", ".join(SUPPORTED_LANGUAGE_CODES)
        ),
    )


def locale_to_tesseract(lang: str | None) -> str:
    """Maps a language locale/alias to its Tesseract language code (default 'eng')."""
    if not lang:
        return "eng"
    cleaned = lang.strip().lower()
    if cleaned in {"eng", "hin", "ben", "tam", "tel", "mar", "mal"}:
        return cleaned
    canonical = normalize_language_code(lang)
    return _CANONICAL_TO_TESSERACT.get(canonical, "eng")

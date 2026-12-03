import logging
from typing import Optional
from fastapi import APIRouter, HTTPException, status
from fastapi.responses import Response
from pydantic import BaseModel
from backend.app.config import get_settings
from backend.app.services.languages import normalize_language_code

logger = logging.getLogger("netrasaathi.audio")
settings = get_settings()

router = APIRouter(prefix="/api/v1/audio", tags=["Audio & Speech Synthesis"])

# Simple in-memory audio cache to prevent duplicate OpenAI TTS calls for common phrases
_TTS_CACHE: dict[str, bytes] = {}

TTS_LANGUAGE_INSTRUCTIONS: dict[str, str] = {
    "ml-IN": (
        "Speak clearly at a steady educational pace using accurate, natural Indian Malayalam (മലയാളം) "
        "pronunciation. Articulate Malayalam words distinctly without an English accent, and pronounce "
        "English technical terms inside brackets clearly."
    ),
    "ta-IN": (
        "Speak clearly at a steady educational pace using accurate, natural Indian Tamil (தமிழ்) pronunciation. "
        "Pronounce English technical terms inside brackets clearly."
    ),
    "te-IN": (
        "Speak clearly at a steady educational pace using accurate, natural Indian Telugu (తెలుగు) pronunciation. "
        "Pronounce English technical terms inside brackets clearly."
    ),
    "bn-IN": (
        "Speak clearly at a steady educational pace using accurate, natural Indian Bengali (বাংলা) pronunciation. "
        "Pronounce English technical terms inside brackets clearly."
    ),
    "mr-IN": (
        "Speak clearly at a steady educational pace using accurate, natural Marathi (मराठी) pronunciation. "
        "Pronounce English technical terms inside brackets clearly."
    ),
    "hi-IN": (
        "Speak clearly at a steady educational pace using accurate, natural Indian Hindi (हिन्दी) pronunciation. "
        "Pronounce English technical terms inside brackets clearly."
    ),
    "en-IN": (
        "Speak clearly at a steady educational pace with a clean, neutral Indian English accent."
    ),
}


class TTSRequest(BaseModel):
    text: str
    lang: Optional[str] = "en-IN"
    speed: Optional[float] = 1.0
    voice: Optional[str] = None


@router.post("/tts", summary="Neural Text-to-Speech synthesis for regional languages")
def generate_speech(req: TTSRequest):
    """
    Synthesizes speech using OpenAI's neural TTS engine.
    Ensures that languages like Malayalam (which often lack native Windows voices)
    produce fluent, natural spoken audio.
    """
    clean_text = req.text.strip()
    if not clean_text:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Text cannot be empty.",
        )

    # Normalize target language and select model
    canonical_lang = normalize_language_code(req.lang)
    configured_tts_model = getattr(settings, "OPENAI_TTS_MODEL", "tts-1")
    # Indian regional languages (especially Malayalam, Tamil, Telugu, Bengali) need gpt-4o-mini-tts
    # with explicit language instructions because legacy tts-1 mispronounces Dravidian scripts.
    preferred_tts_model = (
        "gpt-4o-mini-tts" if canonical_lang != "en-IN" else configured_tts_model
    )

    # Check cache
    tts_voice = req.voice or getattr(settings, "OPENAI_TTS_VOICE", "nova")
    tts_speed = max(0.75, min(req.speed or 1.0, 1.5))
    cache_key = f"{clean_text}_{canonical_lang}_{tts_speed}_{tts_voice}_{preferred_tts_model}"
    if cache_key in _TTS_CACHE:
        return Response(content=_TTS_CACHE[cache_key], media_type="audio/mpeg")

    api_key = settings.OPENAI_API_KEY
    if not api_key or api_key in ["mock", "test", ""] or api_key.startswith("your_openai"):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="OpenAI API key not configured on backend.",
        )

    try:
        from openai import OpenAI

        client = OpenAI(api_key=api_key)
        instructions = TTS_LANGUAGE_INSTRUCTIONS.get(canonical_lang)

        try:
            if preferred_tts_model.startswith("gpt-4o-mini-tts") and instructions:
                response = client.audio.speech.create(
                    model=preferred_tts_model,
                    voice=tts_voice,
                    input=clean_text,
                    instructions=instructions,
                    speed=tts_speed,
                )
            else:
                response = client.audio.speech.create(
                    model=preferred_tts_model,
                    voice=tts_voice,
                    input=clean_text,
                    speed=tts_speed,
                )
        except Exception as primary_exc:
            if preferred_tts_model != configured_tts_model:
                logger.warning(
                    f"Primary TTS model '{preferred_tts_model}' failed ({primary_exc}); "
                    f"falling back to '{configured_tts_model}'."
                )
                response = client.audio.speech.create(
                    model=configured_tts_model,
                    voice=tts_voice,
                    input=clean_text,
                    speed=tts_speed,
                )
            else:
                raise

        audio_bytes = response.content
        if len(_TTS_CACHE) < 150:  # Bound cache size
            _TTS_CACHE[cache_key] = audio_bytes

        return Response(content=audio_bytes, media_type="audio/mpeg")

    except Exception as exc:
        logger.error(f"OpenAI TTS synthesis failed: {exc}", exc_info=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Speech synthesis error: {str(exc)}",
        )


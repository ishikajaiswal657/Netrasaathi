/**
 * Shared Supported Language Definitions for Netrasaathi.
 * Single source of truth used across language dropdowns, speech synthesis,
 * speech recognition, OCR hints, and localized explanations.
 */

export type LanguageCode =
  | 'en-IN'
  | 'hi-IN'
  | 'bn-IN'
  | 'ta-IN'
  | 'te-IN'
  | 'mr-IN'
  | 'ml-IN';

export interface LanguageOption {
  code: LanguageCode;
  label: string;
  nativeLabel: string;
  speechSynthesisLocale: string;
  speechRecognitionLocale: string;
  tesseractCode: string;
}

export const DEFAULT_LANGUAGE_CODE: LanguageCode = 'en-IN';
export const LANGUAGE_STORAGE_KEY = 'netrasaathi_selected_language';

export const SUPPORTED_LANGUAGES: readonly LanguageOption[] = [
  {
    code: 'en-IN',
    label: 'English (India)',
    nativeLabel: 'English (India)',
    speechSynthesisLocale: 'en-IN',
    speechRecognitionLocale: 'en-IN',
    tesseractCode: 'eng',
  },
  {
    code: 'hi-IN',
    label: 'Hindi',
    nativeLabel: 'हिन्दी',
    speechSynthesisLocale: 'hi-IN',
    speechRecognitionLocale: 'hi-IN',
    tesseractCode: 'hin',
  },
  {
    code: 'bn-IN',
    label: 'Bengali',
    nativeLabel: 'বাংলা',
    speechSynthesisLocale: 'bn-IN',
    speechRecognitionLocale: 'bn-IN',
    tesseractCode: 'ben',
  },
  {
    code: 'ta-IN',
    label: 'Tamil',
    nativeLabel: 'தமிழ்',
    speechSynthesisLocale: 'ta-IN',
    speechRecognitionLocale: 'ta-IN',
    tesseractCode: 'tam',
  },
  {
    code: 'te-IN',
    label: 'Telugu',
    nativeLabel: 'తెలుగు',
    speechSynthesisLocale: 'te-IN',
    speechRecognitionLocale: 'te-IN',
    tesseractCode: 'tel',
  },
  {
    code: 'mr-IN',
    label: 'Marathi',
    nativeLabel: 'मराठी',
    speechSynthesisLocale: 'mr-IN',
    speechRecognitionLocale: 'mr-IN',
    tesseractCode: 'mar',
  },
  {
    code: 'ml-IN',
    label: 'Malayalam',
    nativeLabel: 'മലയാളം',
    speechSynthesisLocale: 'ml-IN',
    speechRecognitionLocale: 'ml-IN',
    tesseractCode: 'mal',
  },
] as const;

const SHORT_TO_FULL_CODE: Record<string, LanguageCode> = {
  en: 'en-IN',
  hi: 'hi-IN',
  bn: 'bn-IN',
  ta: 'ta-IN',
  te: 'te-IN',
  mr: 'mr-IN',
  ml: 'ml-IN',
};

export function isSupportedLanguageCode(code: unknown): code is LanguageCode {
  return (
    typeof code === 'string' &&
    SUPPORTED_LANGUAGES.some((lang) => lang.code === code)
  );
}

/**
 * Normalizes any incoming or saved language code to one of the 7 supported codes.
 * Unsupported or removed codes (such as 'en-US' or 'es-ES') reset cleanly to 'en-IN'.
 */
export function normalizeLanguageCode(code?: string | null): LanguageCode {
  if (!code || typeof code !== 'string') {
    return DEFAULT_LANGUAGE_CODE;
  }
  const trimmed = code.trim().replace('_', '-');
  const exact = SUPPORTED_LANGUAGES.find(
    (lang) => lang.code.toLowerCase() === trimmed.toLowerCase()
  );
  if (exact) {
    return exact.code;
  }
  // Map short codes like 'hi' or 'ml' (but never 'en-US' -> 'en-IN' accidentally if explicit; wait:
  // 'en-US' and 'es-ES' must reset to DEFAULT_LANGUAGE_CODE 'en-IN' anyway)
  const lower = trimmed.toLowerCase();
  if (!lower.includes('-') && SHORT_TO_FULL_CODE[lower]) {
    return SHORT_TO_FULL_CODE[lower];
  }
  return DEFAULT_LANGUAGE_CODE;
}

export function getLanguageOption(code?: string | null): LanguageOption {
  const normalized = normalizeLanguageCode(code);
  return (
    SUPPORTED_LANGUAGES.find((lang) => lang.code === normalized) ||
    SUPPORTED_LANGUAGES[0]
  );
}

/**
 * Reads saved language from localStorage.
 * If missing or no longer supported, resets localStorage to 'en-IN' and returns 'en-IN'.
 */
export function getStoredLanguageCode(): LanguageCode {
  if (typeof window === 'undefined') {
    return DEFAULT_LANGUAGE_CODE;
  }
  try {
    const raw = window.localStorage.getItem(LANGUAGE_STORAGE_KEY);
    if (!raw) return DEFAULT_LANGUAGE_CODE;
    if (isSupportedLanguageCode(raw)) {
      return raw;
    }
    window.localStorage.setItem(LANGUAGE_STORAGE_KEY, DEFAULT_LANGUAGE_CODE);
    return DEFAULT_LANGUAGE_CODE;
  } catch {
    return DEFAULT_LANGUAGE_CODE;
  }
}

export function saveStoredLanguageCode(code: string): LanguageCode {
  const normalized = normalizeLanguageCode(code);
  if (typeof window !== 'undefined') {
    try {
      window.localStorage.setItem(LANGUAGE_STORAGE_KEY, normalized);
    } catch {
      // Ignore storage errors in restricted environments
    }
  }
  return normalized;
}

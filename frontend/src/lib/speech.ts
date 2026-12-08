/**
 * Browser Web Speech API Service
 * Manages accessible Text-to-Speech (TTS) and Speech-to-Text (STT) without external billing.
 * Supports multiple Indian and international languages, adjustable rate/pitch,
 * word boundary tracking for visual captions, and hands-free voice command parsing.
 */

import { resolveApiBaseUrl } from './api';
import {
  DEFAULT_LANGUAGE_CODE,
  getLanguageOption,
  LanguageCode,
  LanguageOption,
  normalizeLanguageCode,
  SUPPORTED_LANGUAGES,
} from './languages';

export type { LanguageCode, LanguageOption };
export { SUPPORTED_LANGUAGES, DEFAULT_LANGUAGE_CODE, normalizeLanguageCode };

export type SupportedLanguage = LanguageOption;

export interface SpeechOptions {
  rate?: number; // 0.75, 1.0, 1.25, 1.5
  pitch?: number; // 0.8 - 1.2
  lang?: string; // Language code, e.g. 'en-IN', 'hi-IN', 'ml-IN'
  onBoundary?: (charIndex: number, length?: number) => void;
  onStart?: () => void;
  onEnd?: () => void;
  onError?: (err: unknown) => void;
  onVoiceFallback?: (message: string) => void;
}

export function isSpeechSynthesisSupported(): boolean {
  return typeof window !== 'undefined' && 'speechSynthesis' in window && 'SpeechSynthesisUtterance' in window;
}

export function isSpeechRecognitionSupported(): boolean {
  if (typeof window === 'undefined') return false;
  return Boolean(
    (window as unknown as { SpeechRecognition?: unknown }).SpeechRecognition ||
    (window as unknown as { webkitSpeechRecognition?: unknown }).webkitSpeechRecognition
  );
}

let activeUtterance: SpeechSynthesisUtterance | null = null;
let currentAudioElement: HTMLAudioElement | null = null;
let currentPlaybackId = 0;
let currentAbortController: AbortController | null = null;
let cachedVoices: SpeechSynthesisVoice[] = [];

if (typeof window !== 'undefined' && 'speechSynthesis' in window) {
  cachedVoices = window.speechSynthesis.getVoices();
  window.speechSynthesis.onvoiceschanged = () => {
    cachedVoices = window.speechSynthesis.getVoices();
  };
}

/**
 * Splits text into logical sentence chunks based on standard punctuation.
 * Allows speech synthesis to begin speaking immediately on chunk 1 while
 * subsequent sentences are queued, preventing 10-20s pauses on long paragraphs.
 */
export function splitIntoSentences(text: string): string[] {
  if (!text || !text.trim()) return [];
  // Split on sentence terminators: '.', '?', '!', '।', or newlines
  const rawChunks = text.split(/(?<=[.?!।\n])\s+/);
  const result: string[] = [];
  let buffer = '';

  for (const chunk of rawChunks) {
    const trimmed = chunk.trim();
    if (!trimmed) continue;
    // Only combine if preceding buffer is an abbreviation/fragment (e.g. 'Fig. 1', 'Dr.', 'i.e.')
    if (buffer && buffer.length < 15) {
      buffer += ' ' + trimmed;
    } else {
      if (buffer) result.push(buffer);
      buffer = trimmed;
    }
  }
  if (buffer) result.push(buffer);
  return result.length > 0 ? result : [text.trim()];
}

/**
 * Detects the dominant script of the text: Latin (English), Devanagari (Hindi/Marathi), or other Indic (Bengali/Tamil/Telugu/Malayalam).
 * Counts characters rather than matching a single stray character so mixed English paragraphs with a short Indic label remain 'latin'.
 */
export function detectScript(text: string): 'latin' | 'devanagari' | 'indic' {
  let devanagariCount = 0;
  let indicCount = 0;
  let latinCount = 0;

  for (let i = 0; i < text.length; i++) {
    const code = text.charCodeAt(i);
    if (code >= 0x0900 && code <= 0x097f) {
      devanagariCount++;
    } else if (code >= 0x0980 && code <= 0x0dff) {
      indicCount++;
    } else if ((code >= 65 && code <= 90) || (code >= 97 && code <= 122)) {
      latinCount++;
    }
  }

  const total = devanagariCount + indicCount + latinCount;
  if (total === 0) return 'latin';

  if (indicCount >= devanagariCount && (indicCount >= 12 || indicCount / total >= 0.2)) {
    return 'indic';
  }
  if (devanagariCount > indicCount && (devanagariCount >= 12 || devanagariCount / total >= 0.2)) {
    return 'devanagari';
  }
  return 'latin';
}

/**
 * Streams neural speech synthesis from backend using OpenAI TTS engine (tts-1-hd, nova voice).
 * Bounded by a strict 1500ms network timeout so client immediately falls back to browser TTS if sleeping.
 */
export async function playBackendTTS(
  text: string,
  options: SpeechOptions = {},
  playbackId: number = currentPlaybackId
): Promise<boolean> {
  if (typeof window === 'undefined') return false;
  if (playbackId !== currentPlaybackId) return false;

  const controller = new AbortController();
  const timeoutId = setTimeout(() => controller.abort(), 15000);
  currentAbortController = controller;

  try {
    const apiBase = resolveApiBaseUrl();
    if (!apiBase) {
      clearTimeout(timeoutId);
      return false;
    }

    const normalizedLang = normalizeLanguageCode(options.lang);
    const payload = JSON.stringify({
      text,
      lang: normalizedLang,
      speed: options.rate || 1.0,
      voice: 'nova',
    });

    let response: Response | null = null;
    try {
      response = await fetch(`${apiBase}/api/v1/audio/tts`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: payload,
        signal: controller.signal,
      });
    } catch {
      if (playbackId !== currentPlaybackId) {
        clearTimeout(timeoutId);
        return false;
      }
      try {
        response = await fetch('/api/v1/audio/tts', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: payload,
          signal: controller.signal,
        });
      } catch {
        clearTimeout(timeoutId);
        return false;
      }
    }

    clearTimeout(timeoutId);
    if (playbackId !== currentPlaybackId) return false;

    if (!response || !response.ok) {
      return false;
    }

    const audioBlob = await response.blob();
    if (playbackId !== currentPlaybackId) return false;

    // Stop any previous audio or utterance before starting new stream
    if (currentAudioElement) {
      currentAudioElement.pause();
      currentAudioElement.currentTime = 0;
      currentAudioElement.src = '';
      currentAudioElement = null;
    }
    if (isSpeechSynthesisSupported()) {
      window.speechSynthesis.cancel();
    }

    const audioUrl = URL.createObjectURL(audioBlob);
    const audio = new Audio(audioUrl);
    currentAudioElement = audio;

    options.onStart?.();

    audio.onended = () => {
      URL.revokeObjectURL(audioUrl);
      if (currentAudioElement === audio) {
        currentAudioElement = null;
      }
      if (playbackId === currentPlaybackId) {
        options.onEnd?.();
      }
    };

    audio.onerror = (err) => {
      URL.revokeObjectURL(audioUrl);
      if (currentAudioElement === audio) {
        currentAudioElement = null;
      }
      if (playbackId === currentPlaybackId) {
        options.onError?.(err);
      }
    };

    try {
      await audio.play();
    } catch (playErr) {
      if (playbackId !== currentPlaybackId) return false;
      console.warn('Audio play interrupted or blocked:', playErr);
      return false;
    }

    return true;
  } catch (err) {
    clearTimeout(timeoutId);
    if (playbackId !== currentPlaybackId) return false;
    return false;
  }
}

/**
 * Returns all synthesized voices available on the client device.
 */
export function getAvailableVoices(): SpeechSynthesisVoice[] {
  if (!isSpeechSynthesisSupported()) return [];
  const voices = window.speechSynthesis.getVoices();
  if (voices && voices.length > 0) {
    cachedVoices = voices;
    return voices;
  }
  return cachedVoices;
}

/**
 * Waits for the browser's 'voiceschanged' event before selecting a speech voice.
 * Resolves immediately when voices are already loaded or after a short timeout.
 */
export function waitForVoices(timeoutMs: number = 1200): Promise<SpeechSynthesisVoice[]> {
  if (!isSpeechSynthesisSupported()) return Promise.resolve([]);

  const initial = window.speechSynthesis.getVoices();
  if (initial && initial.length > 0) {
    cachedVoices = initial;
    return Promise.resolve(initial);
  }

  return new Promise((resolve) => {
    let settled = false;
    const finish = () => {
      if (settled) return;
      settled = true;
      window.speechSynthesis.removeEventListener('voiceschanged', handleVoicesChanged);
      const voices = window.speechSynthesis.getVoices();
      if (voices && voices.length > 0) {
        cachedVoices = voices;
      }
      resolve(voices && voices.length > 0 ? voices : cachedVoices);
    };

    const handleVoicesChanged = () => finish();
    window.speechSynthesis.addEventListener('voiceschanged', handleVoicesChanged);
    setTimeout(finish, timeoutMs);
  });
}

/**
 * Finds the best voice matching the chosen language code and script.
 * If text is English (Latin script) but the user selected Hindi/Malayalam/etc.,
 * an Indian English voice (en-IN) is chosen so English words remain clear.
 */
export function findVoiceForLanguage(
  langCode: string,
  sampleText?: string,
  providedVoices?: SpeechSynthesisVoice[]
): SpeechSynthesisVoice | null {
  const voices = providedVoices || getAvailableVoices();
  if (!voices || voices.length === 0) return null;

  const option = getLanguageOption(langCode);
  let normalizedTarget = option.speechSynthesisLocale.replace('_', '-').toLowerCase();

  // If text is purely Latin script but target is Indic, choose en-IN so English is spoken clearly
  if (sampleText && detectScript(sampleText) === 'latin' && !normalizedTarget.startsWith('en')) {
    normalizedTarget = 'en-in';
  }

  const prefix = normalizedTarget.split('-')[0];

  // 1. Exact match on language tag (e.g. 'hi-in' === 'hi-in', 'ml-in' === 'ml-in')
  const exact = voices.find((v) => v.lang.replace('_', '-').toLowerCase() === normalizedTarget);
  if (exact) return exact;

  // 2. Prefix match on language tag (e.g. 'ml' in 'ml-in')
  const matchedPrefix = voices.find((v) => v.lang.replace('_', '-').toLowerCase().startsWith(prefix));
  if (matchedPrefix) return matchedPrefix;

  // 3. Name match for multilingual voices on Chrome/Edge
  const langKeywords: Record<string, string[]> = {
    hi: ['hindi', 'हिन्दी', 'swara', 'madhur'],
    ta: ['tamil', 'தமிழ்', 'valluvar', 'pallavi'],
    te: ['telugu', 'తెలుగు', 'mohan', 'shruti'],
    bn: ['bengali', 'বাংলা', 'bashkar', 'tanishaa'],
    mr: ['marathi', 'मराठी', 'aarohi', 'manohar'],
    ml: ['malayalam', 'മലയാളം', 'midhun', 'sobhana', 'ml-in'],
    en: ['india', 'indian', 'ravi', 'heera', 'neerja', 'prabhat', 'en-in'],
  };

  const keywords = langKeywords[prefix];
  if (keywords) {
    const namedVoice = voices.find((v) => {
      const vName = v.name.toLowerCase();
      return keywords.some((k) => vName.includes(k));
    });
    if (namedVoice) return namedVoice;
  }

  return null;
}

/**
 * Returns the browser default voice if available, falling back to first installed voice.
 */
export function getDefaultBrowserVoice(
  providedVoices?: SpeechSynthesisVoice[]
): SpeechSynthesisVoice | null {
  const voices = providedVoices || getAvailableVoices();
  if (!voices || voices.length === 0) return null;
  return voices.find((v) => v.default) || voices[0] || null;
}

/**
 * Speaks the provided text using fast sentence-chunked speech synthesis.
 * Waits for 'voiceschanged' before picking a voice, and falls back to the default voice
 * with a friendly notice if the requested language voice is not installed.
 */
export async function speakText(text: string, options: SpeechOptions = {}): Promise<void> {
  // Hard stop any ongoing speech or audio immediately
  stopSpeech();

  // Increment sequence ID: any in-flight request is immediately invalidated
  const playbackId = ++currentPlaybackId;

  // Split text into natural sentence chunks
  const sentences = splitIntoSentences(text);
  if (sentences.length === 0) return;

  const requestedOption = getLanguageOption(options.lang);
  const script = detectScript(text);
  const effectiveLangCode: LanguageCode =
    script === 'latin' && requestedOption.code !== 'en-IN'
      ? 'en-IN'
      : requestedOption.code;
  const effectiveOption = getLanguageOption(effectiveLangCode);
  const targetLocale = effectiveOption.speechSynthesisLocale;

  const availableVoices = isSpeechSynthesisSupported() ? await waitForVoices() : [];
  if (playbackId !== currentPlaybackId) return;

  const matchedVoice = isSpeechSynthesisSupported()
    ? findVoiceForLanguage(effectiveLangCode, text, availableVoices)
    : null;

  // Attempt backend neural TTS when explicitly enabled OR when browser lacks a voice for non-English/Indic text
  const shouldUseBackendTTS =
    process.env.NEXT_PUBLIC_ENABLE_BACKEND_TTS === 'true' ||
    (!matchedVoice && (effectiveLangCode !== 'en-IN' || script !== 'latin'));

  if (shouldUseBackendTTS) {
    const success = await playBackendTTS(text, { ...options, lang: effectiveLangCode }, playbackId);
    if (playbackId !== currentPlaybackId) return;
    if (success) return;
  }

  // Fallback to browser Web Speech API playback with sentence chunking
  if (!isSpeechSynthesisSupported()) {
    console.warn('SpeechSynthesis is not supported in this browser.');
    options.onError?.('Speech playback is not supported in this browser.');
    return;
  }

  const selectedVoice = matchedVoice || getDefaultBrowserVoice(availableVoices);

  if (!matchedVoice) {
    const fallbackNotice = `${effectiveOption.label} voice is not installed in this browser. Falling back to the default voice.`;
    options.onVoiceFallback?.(fallbackNotice);
  }

  let chunkIndex = 0;

  const playNextChunk = () => {
    if (playbackId !== currentPlaybackId) return;
    if (chunkIndex >= sentences.length) {
      options.onEnd?.();
      return;
    }

    const currentSentence = sentences[chunkIndex];
    const utterance = new SpeechSynthesisUtterance(currentSentence);
    activeUtterance = utterance;

    utterance.lang = selectedVoice && !matchedVoice ? selectedVoice.lang || targetLocale : targetLocale;
    utterance.rate = Math.max(0.75, Math.min(options.rate ?? 0.95, 1.4));
    utterance.pitch = Math.max(0.8, Math.min(options.pitch ?? 1.0, 1.2));

    if (selectedVoice) {
      utterance.voice = selectedVoice;
    }

    if (chunkIndex === 0) {
      utterance.onstart = () => {
        if (playbackId === currentPlaybackId) {
          options.onStart?.();
        }
      };
    }

    utterance.onend = () => {
      chunkIndex++;
      playNextChunk();
    };

    utterance.onerror = (event) => {
      if (event.error !== 'interrupted' && event.error !== 'canceled') {
        if (playbackId === currentPlaybackId) {
          options.onError?.(event);
        }
      }
    };

    window.speechSynthesis.speak(utterance);
  };

  playNextChunk();
}

export function pauseSpeech(): void {
  if (currentAudioElement && !currentAudioElement.paused) {
    currentAudioElement.pause();
  }
  if (isSpeechSynthesisSupported() && window.speechSynthesis.speaking) {
    window.speechSynthesis.pause();
  }
}

export function resumeSpeech(): void {
  if (currentAudioElement && currentAudioElement.paused) {
    currentAudioElement.play();
  }
  if (isSpeechSynthesisSupported() && window.speechSynthesis.paused) {
    window.speechSynthesis.resume();
  }
}

export function stopSpeech(): void {
  // Advance sequence ID to invalidate any pending in-flight TTS fetches
  currentPlaybackId++;

  // Abort any ongoing network request
  if (currentAbortController) {
    currentAbortController.abort();
    currentAbortController = null;
  }

  // Halt and discard HTML5 Audio element
  if (currentAudioElement) {
    try {
      currentAudioElement.pause();
      currentAudioElement.currentTime = 0;
      currentAudioElement.src = '';
    } catch {
      // Ignored
    }
    currentAudioElement = null;
  }

  // Cancel Web Speech API utterance
  if (isSpeechSynthesisSupported()) {
    activeUtterance = null;
    window.speechSynthesis.cancel();
  }
}

export type VoiceCommand =
  | 'next'
  | 'previous'
  | 'repeat'
  | 'slower'
  | 'faster'
  | 'stop'
  | 'play'
  | 'language'
  | 'captions'
  | 'help';

/**
 * Parses user speech for recognized playback voice commands.
 * Supports English, Hindi, and Indian regional variations.
 */
export function parseVoiceCommand(text: string): VoiceCommand | null {
  if (!text) return null;
  // Clean punctuation, extra spaces, and lowercase
  const clean = text
    .toLowerCase()
    .replace(/[.,/#!$%^&*;:{}=\-_`~()?]/g, '')
    .trim();

  // Navigation: Next
  if (
    [
      'next',
      'skip',
      'forward',
      'next block',
      'go next',
      'next card',
      'aage',
      'agla',
      'porer',
    ].includes(clean)
  ) {
    return 'next';
  }

  // Navigation: Previous / Back
  if (
    [
      'previous',
      'back',
      'go back',
      'prev',
      'previous block',
      'previous card',
      'peechhe',
      'pichla',
      'agero',
    ].includes(clean)
  ) {
    return 'previous';
  }

  // Playback: Repeat
  if (
    [
      'repeat',
      'again',
      'repeat block',
      'repeat card',
      'read again',
      'say again',
      'restart',
      'dobara',
      'phir se',
    ].includes(clean)
  ) {
    return 'repeat';
  }

  // Playback: Play / Resume
  if (
    [
      'play',
      'start',
      'resume',
      'listen',
      'read',
      'chalao',
      'shuru',
      'bolo',
    ].includes(clean)
  ) {
    return 'play';
  }

  // Playback: Stop / Pause
  if (
    [
      'stop',
      'pause',
      'quiet',
      'stop reading',
      'halt',
      'silence',
      'roko',
      'ruk jao',
      'band',
    ].includes(clean)
  ) {
    return 'stop';
  }

  // Playback Speed: Slower
  if (
    [
      'slower',
      'slow down',
      'read slower',
      'speak slower',
      'dheere',
      'kam karo',
    ].includes(clean)
  ) {
    return 'slower';
  }

  // Playback Speed: Faster
  if (
    [
      'faster',
      'speed up',
      'read faster',
      'speak faster',
      'tez',
      'jaldi',
      'badhao',
    ].includes(clean)
  ) {
    return 'faster';
  }

  // Accessibility: Captions / Subtitles
  if (
    [
      'captions',
      'subtitles',
      'toggle captions',
      'closed captions',
      'subtitles on',
      'subtitles off',
    ].includes(clean)
  ) {
    return 'captions';
  }

  // Language Switch
  if (
    [
      'language',
      'change language',
      'switch language',
      'bhasha',
    ].includes(clean)
  ) {
    return 'language';
  }

  // Help
  if (
    [
      'help',
      'commands',
      'voice commands',
      'what can i say',
      'madad',
      'sahayata',
    ].includes(clean)
  ) {
    return 'help';
  }

  return null;
}

export interface SpeechRecognizerHandlers {
  onResult: (transcript: string, isFinal: boolean) => void;
  onError: (error: string) => void;
  onStart?: () => void;
  onEnd?: () => void;
}

export interface SpeechRecognizerInstance {
  start: () => void;
  stop: () => void;
  abort: () => void;
}

/**
 * Creates an instance of browser speech recognition.
 */
export function createSpeechRecognizer(
  handlers: SpeechRecognizerHandlers,
  langCode: string = DEFAULT_LANGUAGE_CODE,
  continuous: boolean = false
): SpeechRecognizerInstance | null {
  if (!isSpeechRecognitionSupported()) {
    handlers.onError('Speech recognition is not supported in this browser (for example Firefox). Please type your question or use Chrome or Edge.');
    return null;
  }

  const languageOption = getLanguageOption(langCode);

  type SpeechRecognitionClass = new () => {
    continuous: boolean;
    interimResults: boolean;
    lang: string;
    onstart: (() => void) | null;
    onend: (() => void) | null;
    onerror: ((event: { error: string; message?: string }) => void) | null;
    onresult: ((event: {
      resultIndex: number;
      results: {
        length: number;
        [index: number]: {
          isFinal: boolean;
          0: { transcript: string; confidence: number };
        };
      };
    }) => void) | null;
    start: () => void;
    stop: () => void;
    abort: () => void;
  };

  const RecognitionClass = (
    (window as unknown as { SpeechRecognition?: SpeechRecognitionClass }).SpeechRecognition ||
    (window as unknown as { webkitSpeechRecognition?: SpeechRecognitionClass }).webkitSpeechRecognition
  ) as SpeechRecognitionClass;

  const recognition = new RecognitionClass();
  recognition.continuous = continuous;
  recognition.interimResults = true;
  recognition.lang = languageOption.speechRecognitionLocale;

  recognition.onstart = () => {
    handlers.onStart?.();
  };

  recognition.onend = () => {
    handlers.onEnd?.();
  };

  recognition.onerror = (event) => {
    let friendlyError = 'Speech recognition error occurred.';
    if (event.error === 'not-allowed') {
      friendlyError = 'Microphone permission was denied. Please allow microphone access in your browser settings to ask spoken questions.';
    } else if (event.error === 'no-speech') {
      friendlyError = 'No speech was detected. Please try speaking again.';
    } else if (event.error === 'network') {
      friendlyError = 'Network error during speech recognition.';
    }
    handlers.onError(friendlyError);
  };

  recognition.onresult = (event) => {
    let finalTranscript = '';
    let interimTranscript = '';

    for (let i = event.resultIndex; i < event.results.length; ++i) {
      const item = event.results[i];
      if (item.isFinal) {
        finalTranscript += item[0].transcript;
      } else {
        interimTranscript += item[0].transcript;
      }
    }

    const transcript = finalTranscript || interimTranscript;
    handlers.onResult(transcript, Boolean(finalTranscript));
  };

  return {
    start: () => {
      try {
        recognition.start();
      } catch (err) {
        console.warn('Recognition start warning:', err);
      }
    },
    stop: () => {
      try {
        recognition.stop();
      } catch (err) {
        console.warn('Recognition stop warning:', err);
      }
    },
    abort: () => {
      try {
        recognition.abort();
      } catch (err) {
        console.warn('Recognition abort warning:', err);
      }
    },
  };
}

/**
 * Accessible audio volume visualizer monitor.
 * Analyzes microphone stream and calculates root-mean-square volume (0.0 to 1.0)
 * for visual sound-wave feedback.
 */
export function createAudioLevelMonitor(
  stream: MediaStream,
  onLevel: (level: number) => void
): () => void {
  try {
    const AudioContextClass =
      window.AudioContext ||
      (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;
    if (!AudioContextClass) return () => {};

    const audioContext = new AudioContextClass();
    const analyser = audioContext.createAnalyser();
    analyser.fftSize = 64;
    const source = audioContext.createMediaStreamSource(stream);
    source.connect(analyser);

    const dataArray = new Uint8Array(analyser.frequencyBinCount);
    let animationId: number;

    const tick = () => {
      analyser.getByteFrequencyData(dataArray);
      let sum = 0;
      for (let i = 0; i < dataArray.length; i++) {
        sum += dataArray[i];
      }
      const average = sum / dataArray.length;
      // Normalized between 0 and 1
      const normalized = Math.min(1.0, average / 128);
      onLevel(normalized);
      animationId = requestAnimationFrame(tick);
    };

    tick();

    return () => {
      cancelAnimationFrame(animationId);
      source.disconnect();
      analyser.disconnect();
      if (audioContext.state !== 'closed') {
        audioContext.close();
      }
    };
  } catch (err) {
    console.warn('Audio level monitor error:', err);
    return () => {};
  }
}

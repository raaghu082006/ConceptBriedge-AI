import type { SupportedLanguage } from '../types/learning';
import { synthesizeVoiceTtsApi } from './apiClient';

export interface LanguageConfig {
  code: SupportedLanguage;
  label: string;
  nativeLabel: string;
  bcp47: 'en-IN' | 'hi-IN' | 'kn-IN';
  shortTag: string;
  sampleGreeting: string;
}

export const LANGUAGE_OPTIONS: Record<SupportedLanguage, LanguageConfig> = {
  english: {
    code: 'english',
    label: 'English',
    nativeLabel: 'English (India)',
    bcp47: 'en-IN',
    shortTag: 'EN',
    sampleGreeting: 'Ask any learning question in English.',
  },
  hindi: {
    code: 'hindi',
    label: 'Hindi',
    nativeLabel: 'हिन्दी (Hindi)',
    bcp47: 'hi-IN',
    shortTag: 'HI',
    sampleGreeting: 'अपना प्रश्न हिन्दी में बोलें या लिखें।',
  },
  kannada: {
    code: 'kannada',
    label: 'Kannada',
    nativeLabel: 'ಕನ್ನಡ (Kannada)',
    bcp47: 'kn-IN',
    shortTag: 'KN',
    sampleGreeting: 'ನಿಮ್ಮ ಪ್ರಶ್ನೆಯನ್ನು ಕನ್ನಡದಲ್ಲಿ ಮಾತನಾಡಿ ಅಥವಾ ಬರೆಯಿರಿ.',
  },
};

export interface SpeechRecognitionLike {
  lang: string;
  continuous: boolean;
  interimResults: boolean;
  onresult:
    | ((
        ev: {
          results: ArrayLike<ArrayLike<{ transcript: string }>> & {
            [i: number]: { isFinal: boolean; 0: { transcript: string } };
          };
        }
      ) => void)
    | null;
  onerror: ((ev: { error: string; message?: string }) => void) | null;
  onend: (() => void) | null;
  start: () => void;
  stop: () => void;
  abort?: () => void;
}

export type MicrophonePermissionState =
  | 'unknown'
  | 'prompt'
  | 'granted'
  | 'denied'
  | 'unavailable'
  | 'insecure_origin';

export function getSpeechRecognitionCtor(): (new () => SpeechRecognitionLike) | null {
  if (typeof window === 'undefined') return null;
  const w = window as unknown as Record<string, unknown>;
  const ctor = w.SpeechRecognition || w.webkitSpeechRecognition;
  return typeof ctor === 'function' ? (ctor as new () => SpeechRecognitionLike) : null;
}

export function isSpeechRecognitionSupported(): boolean {
  return getSpeechRecognitionCtor() !== null;
}

export function isSpeechSynthesisSupported(): boolean {
  return (
    typeof window !== 'undefined' &&
    'speechSynthesis' in window &&
    typeof SpeechSynthesisUtterance !== 'undefined'
  );
}

export function isSecureVoiceContext(): boolean {
  if (typeof window === 'undefined') return true;
  if (window.isSecureContext) return true;
  const host = window.location?.hostname || '';
  return host === 'localhost' || host === '127.0.0.1';
}

export function classifyMicrophoneError(errNameOrMsg: string): {
  state: MicrophonePermissionState;
  message: string;
} {
  const low = String(errNameOrMsg || '').toLowerCase();
  if (
    low.includes('notallowed') ||
    low.includes('permission') ||
    low.includes('service-not-allowed') ||
    low.includes('denied')
  ) {
    return {
      state: 'denied',
      message:
        'Microphone access was denied or dismissed. Click the lock/tune icon beside the browser address bar → Site settings → Microphone → Allow, then click "Retry Permission". You can also type your question below at any time.',
    };
  }
  if (low.includes('notfound') || low.includes('no-device') || low.includes('audio-capture')) {
    return {
      state: 'unavailable',
      message:
        'No active microphone hardware was detected on this device. Connect a microphone and retry, or type your question below.',
    };
  }
  return {
    state: 'unavailable',
    message: `Microphone capture could not start (${errNameOrMsg || 'unknown error'}). Use typed input below anytime.`,
  };
}

export async function queryMicrophonePermission(): Promise<MicrophonePermissionState> {
  if (!isSecureVoiceContext()) return 'insecure_origin';
  if (typeof navigator === 'undefined' || !navigator.mediaDevices?.getUserMedia) {
    return 'unavailable';
  }
  try {
    if (navigator.permissions?.query) {
      const status = await navigator.permissions.query({ name: 'microphone' as PermissionName });
      if (status.state === 'granted' || status.state === 'denied' || status.state === 'prompt') {
        return status.state;
      }
    }
  } catch {
    // Safari / Firefox may not expose microphone permission query
  }
  return 'prompt';
}

export async function requestMicrophonePermission(): Promise<{
  granted: boolean;
  state: MicrophonePermissionState;
  message?: string;
}> {
  if (!isSecureVoiceContext()) {
    return {
      granted: false,
      state: 'insecure_origin',
      message:
        'Microphone access requires HTTPS or http://localhost / http://127.0.0.1. Open ConceptBridge AI on localhost or HTTPS, or type your question below.',
    };
  }
  if (typeof navigator === 'undefined' || !navigator.mediaDevices?.getUserMedia) {
    return {
      granted: false,
      state: 'unavailable',
      message: 'This browser does not expose MediaDevices audio capture. Use the text input below.',
    };
  }
  let stream: MediaStream | null = null;
  try {
    stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    return { granted: true, state: 'granted' };
  } catch (err) {
    const errName = err instanceof Error ? `${err.name} ${err.message}` : String(err);
    const classified = classifyMicrophoneError(errName);
    return { granted: false, state: classified.state, message: classified.message };
  } finally {
    if (stream) {
      for (const track of stream.getTracks()) {
        try {
          track.stop();
        } catch {
          // ignore cleanup failures
        }
      }
    }
  }
}

export function findVoiceForLanguage(lang: SupportedLanguage): {
  voice: SpeechSynthesisVoice | null;
  available: boolean;
  reason?: string;
} {
  if (!isSpeechSynthesisSupported()) {
    return {
      voice: null,
      available: false,
      reason: 'Browser SpeechSynthesis is not supported on this browser.',
    };
  }
  const voices = window.speechSynthesis.getVoices();
  const targetBcp = LANGUAGE_OPTIONS[lang].bcp47.toLowerCase();
  const shortPrefix = targetBcp.split('-')[0];

  if (!voices || voices.length === 0) {
    return {
      voice: null,
      available: false,
      reason: `No browser ${LANGUAGE_OPTIONS[lang].label} voice pack detected yet.`,
    };
  }

  const exact = voices.find((v) => v.lang.toLowerCase() === targetBcp);
  if (exact) return { voice: exact, available: true };

  const prefixMatch = voices.find(
    (v) => v.lang.toLowerCase().startsWith(`${shortPrefix}-`) || v.lang.toLowerCase() === shortPrefix
  );
  if (prefixMatch) return { voice: prefixMatch, available: true };

  // Strict rule: NEVER silently substitute English for Hindi or Kannada
  return {
    voice: null,
    available: false,
    reason: `No ${LANGUAGE_OPTIONS[lang].nativeLabel} (${LANGUAGE_OPTIONS[lang].bcp47}) OS voice is installed.`,
  };
}

export function stripMarkdownForSpeech(text: string): string {
  return text
    .replace(/```[\s\S]*?```/g, ' code snippet omitted ')
    .replace(/\*\*([^*]+)\*\*/g, '$1')
    .replace(/`([^`]+)`/g, '$1')
    .replace(/#{1,6}\s+/g, '')
    .replace(/\s+/g, ' ')
    .trim();
}

export function chunkTextForSpeech(text: string, maxChars = 2200): string[] {
  const clean = stripMarkdownForSpeech(text);
  if (!clean) return [];
  if (clean.length <= maxChars) return [clean];

  const sentences = clean.split(/(?<=[.!?।॥])\s+/);
  const chunks: string[] = [];
  let buf = '';
  for (const s of sentences) {
    const piece = s.trim();
    if (!piece) continue;
    if ((buf ? `${buf} ${piece}` : piece).length <= maxChars) {
      buf = buf ? `${buf} ${piece}` : piece;
    } else {
      if (buf) chunks.push(buf);
      if (piece.length <= maxChars) {
        buf = piece;
      } else {
        for (let i = 0; i < piece.length; i += maxChars) {
          chunks.push(piece.slice(i, i + maxChars));
        }
        buf = '';
      }
    }
  }
  if (buf) chunks.push(buf);
  return chunks;
}

export interface SpeechPlaybackCallbacks {
  onStart?: (source: 'browser' | 'server', meta?: { voiceUsed?: string; languageBcp47?: string }) => void;
  onPause?: () => void;
  onResume?: () => void;
  onEnd?: () => void;
  onError: (msg: string) => void;
}

let activeAudioEl: HTMLAudioElement | null = null;
let activeAudioUrl: string | null = null;
let activePlaybackRunId = 0;
let lastSpeechRequest: {
  text: string;
  lang: SupportedLanguage;
  callbacks: SpeechPlaybackCallbacks;
  options?: { allowBackendTtsFallback?: boolean; voice?: string; preferServerTts?: boolean };
} | null = null;

function revokeActiveAudio() {
  if (activeAudioEl) {
    try {
      activeAudioEl.onended = null;
      activeAudioEl.onerror = null;
      activeAudioEl.onpause = null;
      activeAudioEl.onplay = null;
      activeAudioEl.pause();
      activeAudioEl.src = '';
    } catch {
      // ignore cleanup failures
    }
    activeAudioEl = null;
  }
  if (activeAudioUrl) {
    try {
      URL.revokeObjectURL(activeAudioUrl);
    } catch {
      // ignore cleanup failures
    }
    activeAudioUrl = null;
  }
}

export function pauseSpeaking(): boolean {
  if (activeAudioEl && !activeAudioEl.paused) {
    activeAudioEl.pause();
    return true;
  }
  if (isSpeechSynthesisSupported() && window.speechSynthesis.speaking) {
    window.speechSynthesis.pause();
    return true;
  }
  return false;
}

export function resumeSpeaking(): boolean {
  if (activeAudioEl && activeAudioEl.paused) {
    void activeAudioEl.play().catch(() => {});
    return true;
  }
  if (isSpeechSynthesisSupported() && window.speechSynthesis.paused) {
    window.speechSynthesis.resume();
    return true;
  }
  return false;
}

export function stopSpeaking(): void {
  activePlaybackRunId += 1;
  revokeActiveAudio();
  if (isSpeechSynthesisSupported()) {
    try {
      window.speechSynthesis.cancel();
    } catch {
      // ignore
    }
  }
}

export function replayLastSpeech(): boolean {
  if (!lastSpeechRequest) return false;
  return speakTextInLanguage(
    lastSpeechRequest.text,
    lastSpeechRequest.lang,
    lastSpeechRequest.callbacks,
    lastSpeechRequest.options
  );
}

function speakViaBrowserSpeech(
  clean: string,
  lang: SupportedLanguage,
  callbacks: SpeechPlaybackCallbacks,
  runId: number
): boolean {
  const voiceCheck = findVoiceForLanguage(lang);
  if (!voiceCheck.available || !voiceCheck.voice) {
    return false;
  }
  try {
    const utter = new SpeechSynthesisUtterance(clean);
    utter.voice = voiceCheck.voice;
    utter.lang = LANGUAGE_OPTIONS[lang].bcp47;
    utter.rate = 0.98;
    utter.onstart = () => {
      if (runId !== activePlaybackRunId) return;
      callbacks.onStart?.('browser', {
        voiceUsed: voiceCheck.voice?.name || LANGUAGE_OPTIONS[lang].bcp47,
        languageBcp47: LANGUAGE_OPTIONS[lang].bcp47,
      });
    };
    utter.onpause = () => {
      if (runId === activePlaybackRunId) callbacks.onPause?.();
    };
    utter.onresume = () => {
      if (runId === activePlaybackRunId) callbacks.onResume?.();
    };
    utter.onend = () => {
      if (runId === activePlaybackRunId) callbacks.onEnd?.();
    };
    utter.onerror = (ev) => {
      if (runId !== activePlaybackRunId) return;
      callbacks.onEnd?.();
      callbacks.onError(`Voice playback interrupted (${ev.error || 'audio error'}).`);
    };
    window.speechSynthesis.speak(utter);
    return true;
  } catch (err) {
    callbacks.onError(err instanceof Error ? err.message : 'Unable to start browser speech.');
    return false;
  }
}

export function speakTextInLanguage(
  text: string,
  lang: SupportedLanguage,
  callbacks: SpeechPlaybackCallbacks,
  options?: { allowBackendTtsFallback?: boolean; voice?: string; preferServerTts?: boolean }
): boolean {
  const clean = stripMarkdownForSpeech(text);
  if (!clean) {
    callbacks.onError('There is no spoken content available for this reply.');
    return false;
  }

  lastSpeechRequest = { text: clean, lang, callbacks, options };
  stopSpeaking();
  const runId = activePlaybackRunId;

  const chunks = chunkTextForSpeech(clean, 2200);
  const useBackend = options?.allowBackendTtsFallback !== false;
  // Always try Google Cloud / server TTS first for Kannada, and whenever preferServerTts is enabled
  const shouldTryServerFirst = useBackend && (lang === 'kannada' || options?.preferServerTts !== false);

  if (shouldTryServerFirst) {
    let chunkIndex = 0;

    const playNextChunk = () => {
      if (runId !== activePlaybackRunId) return;
      if (chunkIndex >= chunks.length) {
        revokeActiveAudio();
        callbacks.onEnd?.();
        return;
      }
      const chunk = chunks[chunkIndex];
      void synthesizeVoiceTtsApi(chunk, lang, options?.voice)
        .then(({ blob, language: respLang, voice: respVoice }) => {
          if (runId !== activePlaybackRunId) return;
          revokeActiveAudio();
          const url = URL.createObjectURL(blob);
          activeAudioUrl = url;
          const audio = new Audio(url);
          activeAudioEl = audio;
          audio.onplay = () => {
            if (runId === activePlaybackRunId) {
              callbacks.onStart?.('server', {
                voiceUsed: respVoice,
                languageBcp47: respLang,
              });
            }
          };
          audio.onpause = () => {
            if (runId === activePlaybackRunId && !audio.ended && audio.currentTime > 0) {
              callbacks.onPause?.();
            }
          };
          audio.onended = () => {
            chunkIndex += 1;
            playNextChunk();
          };
          audio.onerror = () => {
            revokeActiveAudio();
            if (runId === activePlaybackRunId) {
              callbacks.onEnd?.();
              callbacks.onError('Unable to play synthesized speech audio.');
            }
          };
          return audio.play().catch((playErr) => {
            revokeActiveAudio();
            if (runId !== activePlaybackRunId) return;
            callbacks.onEnd?.();
            const isAutoplayBlocked =
              playErr instanceof DOMException && playErr.name === 'NotAllowedError';
            callbacks.onError(
              isAutoplayBlocked
                ? 'Browser blocked automatic audio playback. Click Play / Replay to listen.'
                : 'Unable to play synthesized speech audio.'
            );
          });
        })
        .catch((err) => {
          if (runId !== activePlaybackRunId) return;
          // For English and Hindi, browser speechSynthesis remains a helpful fallback when server TTS isn't configured
          if (lang !== 'kannada' && speakViaBrowserSpeech(clean, lang, callbacks, runId)) {
            return;
          }
          // Even for Kannada, check if user somehow installed a real kn-IN OS voice when server failed
          if (lang === 'kannada' && speakViaBrowserSpeech(clean, lang, callbacks, runId)) {
            return;
          }
          callbacks.onEnd?.();
          const voiceCheck = findVoiceForLanguage(lang);
          const serverMsg = err instanceof Error ? err.message : 'Server TTS is unavailable.';
          callbacks.onError(
            `${serverMsg}${voiceCheck.reason ? ` (${voiceCheck.reason})` : ''} Written response remains available below.`
          );
        });
    };

    playNextChunk();
    return true;
  }

  if (speakViaBrowserSpeech(clean, lang, callbacks, runId)) {
    return true;
  }

  const voiceCheck = findVoiceForLanguage(lang);
  callbacks.onError(
    `${voiceCheck.reason || `No ${LANGUAGE_OPTIONS[lang].nativeLabel} voice installed.`} Written explanation remains visible below.`
  );
  return false;
}

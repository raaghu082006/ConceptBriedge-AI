import {
  AlertTriangle,
  Globe2,
  HelpCircle,
  Loader2,
  Mic,
  MicOff,
  Pause,
  Play,
  RefreshCw,
  RotateCcw,
  Send,
  Sparkles,
  Volume2,
  VolumeX,
} from 'lucide-react';
import { useEffect, useMemo, useRef, useState } from 'react';
import type {
  ConceptNode,
  Subject,
  SupportedLanguage,
  TutorMessage,
  TutorMode,
  VoiceCapabilities,
} from '../types/learning';
import { fetchVoiceCapabilitiesApi, sendTutorMessage } from '../utils/apiClient';
import {
  classifyMicrophoneError,
  findVoiceForLanguage,
  getSpeechRecognitionCtor,
  isSecureVoiceContext,
  isSpeechRecognitionSupported,
  isSpeechSynthesisSupported,
  LANGUAGE_OPTIONS,
  pauseSpeaking,
  queryMicrophonePermission,
  requestMicrophonePermission,
  resumeSpeaking,
  speakTextInLanguage,
  stopSpeaking,
  type MicrophonePermissionState,
  type SpeechRecognitionLike,
} from '../utils/voiceEngine';

interface VoiceTutorPanelProps {
  subjects: Subject[];
  activeSubjectId: string;
  activeConceptId?: string;
  language: SupportedLanguage;
  compact?: boolean;
  onChangeSubject?: (subjectId: string) => void;
  onChangeLanguage?: (lang: SupportedLanguage) => void;
  onUpdateSubject: (updated: Subject) => void;
}

const MODE_OPTIONS: Array<{ id: TutorMode; label: string }> = [
  { id: 'explain', label: 'Explain' },
  { id: 'derivation', label: 'Step-by-Step' },
  { id: 'practice', label: 'Practice Help' },
  { id: 'revision', label: 'Recall Check' },
];

export function VoiceTutorPanel({
  subjects,
  activeSubjectId,
  activeConceptId,
  language,
  compact = false,
  onChangeSubject,
  onChangeLanguage,
  onUpdateSubject,
}: VoiceTutorPanelProps) {
  const activeSubject = subjects.find((s) => s.id === activeSubjectId) ?? subjects[0];
  const [selectedConceptId, setSelectedConceptId] = useState<string>(activeConceptId ?? '');
  const [mode, setMode] = useState<TutorMode>('explain');
  const [inputText, setInputText] = useState('');
  const [recognizedInterim, setRecognizedInterim] = useState('');
  const [micPermission, setMicPermission] = useState<MicrophonePermissionState>('prompt');
  const [isRequestingMic, setIsRequestingMic] = useState(false);
  const [isListening, setIsListening] = useState(false);
  const [isProcessing, setIsProcessing] = useState(false);
  const [playbackState, setPlaybackState] = useState<'idle' | 'speaking' | 'paused'>('idle');
  const [playbackSource, setPlaybackSource] = useState<'browser' | 'server' | null>(null);
  const [voiceUsedLabel, setVoiceUsedLabel] = useState<string | null>(null);
  const [autoSpeakReply, setAutoSpeakReply] = useState(true);
  const [voiceError, setVoiceError] = useState('');
  const [tutorError, setTutorError] = useState('');
  const [pendingUserMsg, setPendingUserMsg] = useState<TutorMessage | null>(null);
  const [voicesVersion, setVoicesVersion] = useState(0);
  const [serverCapabilities, setServerCapabilities] = useState<VoiceCapabilities | null>(null);

  const recognitionRef = useRef<SpeechRecognitionLike | null>(null);
  const startingLockRef = useRef(false);

  useEffect(() => {
    if (activeConceptId !== undefined) setSelectedConceptId(activeConceptId);
  }, [activeConceptId]);

  useEffect(() => {
    let active = true;
    void queryMicrophonePermission().then((state) => {
      if (active) setMicPermission(state);
    });
    void fetchVoiceCapabilitiesApi()
      .then((cap) => {
        if (active) setServerCapabilities(cap);
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    if (!isSpeechSynthesisSupported()) return;
    const handler = () => setVoicesVersion((v) => v + 1);
    window.speechSynthesis.addEventListener?.('voiceschanged', handler);
    return () => {
      window.speechSynthesis.removeEventListener?.('voiceschanged', handler);
    };
  }, []);

  useEffect(() => {
    return () => {
      try {
        recognitionRef.current?.abort?.();
      } catch {
        // ignore
      }
      recognitionRef.current = null;
      stopSpeaking();
    };
  }, []);

  const recSupported = isSpeechRecognitionSupported();
  const secureOrigin = isSecureVoiceContext();
  const voiceAvailability = useMemo(() => {
    void voicesVersion;
    return findVoiceForLanguage(language);
  }, [language, voicesVersion]);

  const selectedConcept: ConceptNode | undefined = activeSubject?.concepts.find(
    (c) => c.id === selectedConceptId
  );

  const conversationList = useMemo(() => {
    const base = activeSubject?.conversations ?? [];
    if (pendingUserMsg) return [...base, pendingUserMsg];
    return base;
  }, [activeSubject?.conversations, pendingUserMsg]);

  const latestAssistantReply = useMemo(() => {
    for (let i = conversationList.length - 1; i >= 0; i -= 1) {
      if (conversationList[i].role === 'assistant') return conversationList[i];
    }
    return null;
  }, [conversationList]);

  async function submitQuestion(rawQuestion: string) {
    const clean = rawQuestion.trim();
    if (!clean || !activeSubject || isProcessing) return;
    setTutorError('');
    setInputText('');
    setRecognizedInterim('');

    const optimistic: TutorMessage = {
      id: `pending-${Date.now()}`,
      role: 'user',
      content: clean,
      mode,
      conceptId: selectedConcept?.id,
      createdAt: new Date().toISOString(),
    };
    setPendingUserMsg(optimistic);
    setIsProcessing(true);

    try {
      const res = await sendTutorMessage({
        subjectId: activeSubject.id,
        subjectName: activeSubject.name,
        category: activeSubject.category,
        level: activeSubject.level,
        pedagogyFocus: activeSubject.pedagogyFocus,
        mode,
        conceptId: selectedConcept?.id,
        conceptName: selectedConcept?.name,
        conceptSummary: selectedConcept?.summary,
        materialsSummary: activeSubject.materials.map((m) => m.title).join(', '),
        language,
        history: activeSubject.conversations.slice(-6),
        message: clean,
      });

      const userSaved: TutorMessage = res.userMessage ?? optimistic;
      const assistantSaved: TutorMessage = res.assistantMessage ?? {
        id: `asst-${Date.now()}`,
        role: 'assistant',
        content: res.reply,
        mode,
        conceptId: selectedConcept?.id,
        createdAt: new Date().toISOString(),
      };

      onUpdateSubject({
        ...activeSubject,
        conversations: [...activeSubject.conversations, userSaved, assistantSaved],
      });

      if (autoSpeakReply) {
        triggerSpeakReply(assistantSaved.content);
      }
    } catch (err) {
      setTutorError(
        err instanceof Error
          ? err.message
          : 'Unable to reach AI Tutor right now. Check your connection or subscription status.'
      );
      setInputText(clean);
    } finally {
      setPendingUserMsg(null);
      setIsProcessing(false);
    }
  }

  function triggerSpeakReply(text: string) {
    setVoiceError('');
    speakTextInLanguage(
      text,
      language,
      {
        onStart: (source, meta) => {
          setPlaybackSource(source);
          setVoiceUsedLabel(meta?.voiceUsed || null);
          setPlaybackState('speaking');
        },
        onPause: () => setPlaybackState('paused'),
        onResume: () => setPlaybackState('speaking'),
        onEnd: () => {
          setPlaybackState('idle');
          setPlaybackSource(null);
          setVoiceUsedLabel(null);
        },
        onError: (msg) => {
          setPlaybackState('idle');
          setPlaybackSource(null);
          setVoiceUsedLabel(null);
          setVoiceError(msg);
        },
      },
      { allowBackendTtsFallback: true }
    );
  }

  function handleStopSpeaking() {
    stopSpeaking();
    setPlaybackState('idle');
    setPlaybackSource(null);
    setVoiceUsedLabel(null);
  }

  function handlePauseOrResume() {
    if (playbackState === 'speaking') {
      if (pauseSpeaking()) setPlaybackState('paused');
    } else if (playbackState === 'paused') {
      if (resumeSpeaking()) setPlaybackState('speaking');
    }
  }

  async function handleStartListening() {
    if (startingLockRef.current || isListening) return;
    startingLockRef.current = true;
    setVoiceError('');
    setTutorError('');

    try {
      if (!secureOrigin) {
        setMicPermission('insecure_origin');
        setVoiceError(
          'Microphone requires HTTPS or http://localhost / http://127.0.0.1. Type your question below instead.'
        );
        return;
      }

      const Ctor = getSpeechRecognitionCtor();
      if (!Ctor) {
        setVoiceError(
          'Live browser speech recognition is unsupported here (supported on desktop/Android Chrome and Edge). Type your question below anytime.'
        );
        return;
      }

      handleStopSpeaking();
      setIsRequestingMic(true);
      const perm = await requestMicrophonePermission();
      setIsRequestingMic(false);
      setMicPermission(perm.state);
      if (!perm.granted) {
        setVoiceError(perm.message || 'Microphone permission is not granted.');
        return;
      }

      try {
        recognitionRef.current?.abort?.();
      } catch {
        // ignore
      }

      const recognition = new Ctor();
      recognition.lang = LANGUAGE_OPTIONS[language].bcp47;
      recognition.continuous = false;
      recognition.interimResults = true;
      let latestTranscript = '';

      recognition.onresult = (event) => {
        let interim = '';
        let finalStr = '';
        for (let i = 0; i < event.results.length; i += 1) {
          const item = event.results[i];
          const text = item?.[0]?.transcript || '';
          if (item?.isFinal) finalStr += text + ' ';
          else interim += text;
        }
        const combined = (finalStr + interim).trim();
        latestTranscript = combined;
        setRecognizedInterim(combined);
        if (finalStr.trim()) {
          setInputText(finalStr.trim());
        }
      };

      recognition.onerror = (ev) => {
        setIsListening(false);
        recognitionRef.current = null;
        if (ev.error === 'not-allowed' || ev.error === 'service-not-allowed') {
          const classified = classifyMicrophoneError(ev.error);
          setMicPermission(classified.state);
          setVoiceError(classified.message);
        } else if (ev.error === 'language-not-supported') {
          setVoiceError(
            `Speech recognition for ${LANGUAGE_OPTIONS[language].nativeLabel} is unavailable in this browser. Type your question in ${LANGUAGE_OPTIONS[language].label} below.`
          );
        } else if (ev.error === 'no-speech') {
          setVoiceError('No speech detected. Click the microphone button and speak clearly.');
        } else {
          setVoiceError(`Voice capture stopped (${ev.error}). You can retry or type below.`);
        }
      };

      recognition.onend = () => {
        setIsListening(false);
        recognitionRef.current = null;
        const captured = latestTranscript.trim();
        if (captured) {
          setInputText(captured);
          void submitQuestion(captured);
        }
      };

      recognitionRef.current = recognition;
      recognition.start();
      setIsListening(true);
    } catch (err) {
      setIsListening(false);
      setIsRequestingMic(false);
      setVoiceError(
        err instanceof Error ? err.message : 'Unable to start speech recognition.'
      );
    } finally {
      startingLockRef.current = false;
    }
  }

  function handleStopListening() {
    try {
      recognitionRef.current?.stop();
    } catch {
      // ignore
    }
    setIsListening(false);
  }

  if (!activeSubject) {
    return (
      <div className="cb-steel-card rounded-2xl p-8 text-center text-sm text-slate-600 dark:text-[#A3ADBA]">
        Create or upload a subject first to launch the AI Voice Tutor.
      </div>
    );
  }

  const langMeta = LANGUAGE_OPTIONS[language];
  const anyAudioSupported =
    voiceAvailability.available || Boolean(serverCapabilities?.configured);

  return (
    <div
      className={`cb-steel-card rounded-2xl flex flex-col overflow-hidden ${
        compact ? 'h-[580px]' : 'min-h-[660px]'
      }`}
    >
      {/* Prominent Microphone & Language Control Header */}
      <div className="p-4 sm:p-5 border-b border-slate-200 dark:border-[#394553] bg-slate-50/80 dark:bg-[#20262E] space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <button
              type="button"
              onClick={isListening ? handleStopListening : () => void handleStartListening()}
              disabled={isProcessing || isRequestingMic}
              data-testid="voice-mic-button"
              aria-label={isListening ? 'Stop listening' : 'Start voice listening'}
              className={`w-12 h-12 rounded-2xl flex items-center justify-center border transition-all shadow-sm shrink-0 ${
                isListening
                  ? 'bg-rose-600 text-white border-rose-500 ring-4 ring-rose-500/25'
                  : 'bg-[#171B21] text-[#55C7B0] border-[#55C7B0]/50 hover:border-[#55C7B0] hover:bg-[#252D37]'
              }`}
            >
              {isRequestingMic ? (
                <Loader2 className="w-5 h-5 animate-spin" />
              ) : isListening ? (
                <MicOff className="w-5 h-5" />
              ) : (
                <Mic className="w-5 h-5" />
              )}
            </button>

            <div>
              <h3 className="font-display text-sm sm:text-base font-bold text-slate-900 dark:text-[#F0F3F6] flex items-center gap-2">
                <span>AI Voice Tutor</span>
                <span className="px-2 py-0.5 rounded-md text-[10px] font-mono bg-[#55C7B0]/15 text-[#0F9D85] dark:text-[#55C7B0] border border-[#55C7B0]/35">
                  {langMeta.bcp47}
                </span>
              </h3>
              <p className="text-[11px] text-slate-600 dark:text-[#A3ADBA] mt-0.5">
                {isRequestingMic
                  ? 'Requesting browser microphone access...'
                  : isListening
                    ? `Recording in ${langMeta.nativeLabel} — click microphone to finish`
                    : playbackState === 'speaking'
                      ? `Reading aloud (${playbackSource === 'server' ? 'Google Cloud / Server TTS' : 'Browser Voice'}${voiceUsedLabel ? ` · ${voiceUsedLabel}` : ''})`
                      : playbackState === 'paused'
                        ? `Speech playback paused${voiceUsedLabel ? ` · ${voiceUsedLabel}` : ''}`
                        : `Ready · ${langMeta.nativeLabel} · Press Mic or type below`}
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {isListening && (
              <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-semibold bg-rose-500/15 text-rose-700 dark:text-rose-300 border border-rose-500/30">
                <span className="w-2 h-2 rounded-full bg-rose-500 animate-ping" />
                Listening
              </span>
            )}
            {isProcessing && (
              <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-semibold bg-slate-200 dark:bg-[#252D37] text-slate-700 dark:text-[#F0F3F6] border border-slate-300 dark:border-[#536273]">
                <Loader2 className="w-3 h-3 animate-spin" />
                Thinking
              </span>
            )}
            {playbackState === 'speaking' && (
              <button
                type="button"
                onClick={handlePauseOrResume}
                className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-xs font-medium bg-[#55C7B0]/15 text-[#0F9D85] dark:text-[#55C7B0] border border-[#55C7B0]/35"
              >
                <Pause className="w-3 h-3" /> Pause
              </button>
            )}
            {playbackState === 'paused' && (
              <button
                type="button"
                onClick={handlePauseOrResume}
                className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-xs font-medium bg-[#55C7B0]/15 text-[#0F9D85] dark:text-[#55C7B0] border border-[#55C7B0]/35"
              >
                <Play className="w-3 h-3" /> Resume
              </button>
            )}
            {playbackState !== 'idle' && (
              <button
                type="button"
                onClick={handleStopSpeaking}
                data-testid="voice-stop-speaking"
                className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-xs font-medium bg-rose-500/15 text-rose-700 dark:text-rose-300 border border-rose-500/30"
              >
                <VolumeX className="w-3 h-3" /> Stop
              </button>
            )}
          </div>
        </div>

        {/* Selectors Row */}
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
          {onChangeSubject && subjects.length > 0 && (
            <select
              aria-label="Tutor Subject"
              value={activeSubject.id}
              onChange={(e) => onChangeSubject(e.target.value)}
              className="px-3 py-2 text-xs rounded-lg bg-white dark:bg-[#171B21] border border-slate-300 dark:border-[#394553] text-slate-900 dark:text-[#F0F3F6]"
            >
              {subjects.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.name}
                </option>
              ))}
            </select>
          )}

          <select
            aria-label="Focus Concept"
            value={selectedConceptId}
            onChange={(e) => setSelectedConceptId(e.target.value)}
            className="px-3 py-2 text-xs rounded-lg bg-white dark:bg-[#171B21] border border-slate-300 dark:border-[#394553] text-slate-900 dark:text-[#F0F3F6]"
          >
            <option value="">All Subject Concepts</option>
            {activeSubject.concepts.map((c) => (
              <option key={c.id} value={c.id}>
                {c.name}
              </option>
            ))}
          </select>

          {onChangeLanguage && (
            <div className="flex items-center gap-1.5">
              <Globe2 className="w-3.5 h-3.5 text-slate-500 dark:text-[#A8B5C4] shrink-0" />
              <select
                aria-label="Tutor Language"
                value={language}
                onChange={(e) => {
                  handleStopSpeaking();
                  onChangeLanguage(e.target.value as SupportedLanguage);
                }}
                data-testid="tutor-language-select"
                className="flex-1 px-2.5 py-2 text-xs rounded-lg bg-white dark:bg-[#171B21] border border-slate-300 dark:border-[#394553] text-slate-900 dark:text-[#F0F3F6]"
              >
                <option value="english">English (en-IN)</option>
                <option value="hindi">हिन्दी · Hindi (hi-IN)</option>
                <option value="kannada">ಕನ್ನಡ · Kannada (kn-IN)</option>
              </select>
            </div>
          )}
        </div>

        {/* Modes + Audio Playback Controls */}
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap gap-1.5">
            {MODE_OPTIONS.map((opt) => (
              <button
                key={opt.id}
                type="button"
                onClick={() => setMode(opt.id)}
                className={`px-2.5 py-1 rounded-lg text-[11px] font-medium transition-colors ${
                  mode === opt.id
                    ? 'bg-slate-900 text-white dark:bg-[#536273] dark:text-[#F0F3F6]'
                    : 'bg-white dark:bg-[#171B21] text-slate-600 dark:text-[#A3ADBA] border border-slate-200 dark:border-[#394553]'
                }`}
              >
                {opt.label}
              </button>
            ))}
          </div>

          <div className="flex flex-wrap items-center gap-2 text-[11px]">
            {latestAssistantReply && (
              <button
                type="button"
                onClick={() => triggerSpeakReply(latestAssistantReply.content)}
                className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-white dark:bg-[#252D37] border border-slate-300 dark:border-[#536273] text-slate-700 dark:text-[#F0F3F6] hover:border-[#55C7B0]"
              >
                <RotateCcw className="w-3 h-3" />
                <span>Repeat Reply</span>
              </button>
            )}
            <label className="inline-flex items-center gap-1.5 text-slate-600 dark:text-[#A3ADBA] cursor-pointer">
              <input
                type="checkbox"
                checked={autoSpeakReply}
                onChange={(e) => setAutoSpeakReply(e.target.checked)}
                className="rounded border-slate-300 accent-[#55C7B0]"
              />
              <span>Auto-read replies</span>
            </label>
          </div>
        </div>

        {/* Honest Separated Voice Diagnostics (never conflates recognition, OS voice & Server TTS) */}
        <div className="rounded-xl bg-white dark:bg-[#171B21] border border-slate-200 dark:border-[#394553] px-3 py-2 text-[11px] text-slate-600 dark:text-[#A3ADBA] flex flex-wrap items-center justify-between gap-2">
          <span>
            Mic: <strong className="text-slate-900 dark:text-[#F0F3F6]">{micPermission}</strong> ·
            Recognition: <strong className="text-slate-900 dark:text-[#F0F3F6]">{recSupported && secureOrigin ? langMeta.bcp47 : 'Text fallback'}</strong> ·
            Browser Voice ({langMeta.bcp47}):{' '}
            <strong className="text-slate-900 dark:text-[#F0F3F6]">
              {voiceAvailability.available ? voiceAvailability.voice?.name : 'Not installed'}
            </strong> ·
            Server TTS:{' '}
            <strong className={serverCapabilities?.configured ? 'text-emerald-600 dark:text-[#35BFA0]' : 'text-amber-600 dark:text-amber-300'}>
              {serverCapabilities?.configured
                ? `Available (${serverCapabilities.voices?.[langMeta.bcp47] || serverCapabilities.provider})`
                : anyAudioSupported
                  ? 'Unconfigured (browser voice active)'
                  : 'Not configured'}
            </strong>
          </span>
          {(micPermission === 'denied' || micPermission === 'unavailable') && (
            <button
              type="button"
              onClick={() => void handleStartListening()}
              data-testid="retry-mic-permission-btn"
              className="inline-flex items-center gap-1 px-2.5 py-1 rounded-md bg-[#55C7B0]/15 text-[#0F9D85] dark:text-[#55C7B0] border border-[#55C7B0]/40 font-semibold"
            >
              <RefreshCw className="w-3 h-3" />
              Retry Permission
            </button>
          )}
        </div>
      </div>

      {/* Live Transcribed Speech Preview */}
      {recognizedInterim && (
        <div className="px-4 py-2 bg-[#55C7B0]/10 border-b border-[#55C7B0]/25 text-xs text-slate-800 dark:text-[#F0F3F6]">
          <span className="font-semibold">Recognized speech:</span> &ldquo;{recognizedInterim}&rdquo;
        </div>
      )}

      {/* Conversation History */}
      <div className="flex-1 overflow-y-auto p-4 sm:p-5 space-y-4">
        {conversationList.length === 0 ? (
          <div className="h-full flex flex-col items-center justify-center text-center py-8 space-y-2">
            <Sparkles className="w-6 h-6 text-[#55C7B0]" />
            <p className="text-sm font-medium text-slate-800 dark:text-[#F0F3F6]">
              {langMeta.sampleGreeting}
            </p>
            <p className="text-xs text-slate-500 dark:text-[#A3ADBA] max-w-md">
              Click the teal microphone button above to speak in {langMeta.nativeLabel}, or type your question below anytime.
            </p>
          </div>
        ) : (
          conversationList.map((msg) => {
            const isUser = msg.role === 'user';
            return (
              <div key={msg.id} className={`flex ${isUser ? 'justify-end' : 'justify-start'}`}>
                <div
                  className={`max-w-[88%] rounded-2xl px-4 py-3 text-xs sm:text-sm leading-relaxed space-y-2 ${
                    isUser
                      ? 'bg-slate-900 text-white dark:bg-[#313B47] dark:text-[#F0F3F6]'
                      : 'bg-slate-100 dark:bg-[#20262E] border border-slate-200 dark:border-[#394553] text-slate-800 dark:text-[#F0F3F6]'
                  }`}
                >
                  <div className="whitespace-pre-wrap">{msg.content}</div>
                  {!isUser && (
                    <div className="flex flex-wrap items-center gap-3 pt-1.5 border-t border-slate-200/70 dark:border-[#394553]">
                      <button
                        type="button"
                        onClick={() => triggerSpeakReply(msg.content)}
                        className="inline-flex items-center gap-1 text-[11px] font-medium text-slate-700 dark:text-[#55C7B0] hover:underline"
                      >
                        <Volume2 className="w-3 h-3" />
                        <span>Read Aloud ({langMeta.shortTag})</span>
                      </button>
                      {playbackState !== 'idle' && (
                        <button
                          type="button"
                          onClick={handleStopSpeaking}
                          className="inline-flex items-center gap-1 text-[11px] font-medium text-rose-600 dark:text-rose-400 hover:underline"
                        >
                          <VolumeX className="w-3 h-3" />
                          <span>Stop</span>
                        </button>
                      )}
                    </div>
                  )}
                </div>
              </div>
            );
          })
        )}
      </div>

      {/* Explicit Mic Permission / Audio / Tutor Diagnostics */}
      {(voiceError || tutorError) && (
        <div className="mx-4 mb-2 px-3.5 py-2.5 rounded-xl bg-amber-500/10 border border-amber-500/35 text-xs text-amber-800 dark:text-amber-200 space-y-1.5">
          <div className="flex items-start gap-2">
            <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5" />
            <span className="flex-1">{voiceError || tutorError}</span>
          </div>
          {micPermission === 'denied' && (
            <div className="flex flex-wrap items-center gap-3 pl-6 text-[11px]">
              <span className="inline-flex items-center gap-1 text-slate-600 dark:text-[#A3ADBA]">
                <HelpCircle className="w-3 h-3" />
                Chrome/Edge: Address bar icon → Site settings → Microphone → Allow
              </span>
              <button
                type="button"
                onClick={() => void handleStartListening()}
                className="font-semibold underline text-[#0F9D85] dark:text-[#55C7B0]"
              >
                Retry Permission
              </button>
            </div>
          )}
        </div>
      )}

      {/* Always-available Text Input Fallback */}
      <form
        onSubmit={(e) => {
          e.preventDefault();
          void submitQuestion(inputText);
        }}
        className="p-3 sm:p-4 border-t border-slate-200 dark:border-[#394553] bg-slate-50/70 dark:bg-[#20262E] flex items-center gap-2"
      >
        <input
          type="text"
          value={inputText}
          onChange={(e) => setInputText(e.target.value)}
          placeholder={`Type a question in ${langMeta.label} (${langMeta.bcp47})...`}
          data-testid="voice-tutor-input"
          disabled={isProcessing}
          className="flex-1 px-3.5 py-2.5 text-xs sm:text-sm rounded-xl bg-white dark:bg-[#171B21] border border-slate-300 dark:border-[#394553] text-slate-900 dark:text-[#F0F3F6] focus:outline-none focus:ring-2 focus:ring-[#55C7B0]"
        />
        <button
          type="submit"
          disabled={isProcessing || !inputText.trim()}
          data-testid="voice-tutor-send"
          className="inline-flex items-center gap-1.5 px-4 py-2.5 rounded-xl text-xs font-semibold bg-slate-900 hover:bg-slate-800 dark:bg-[#55C7B0] dark:hover:bg-[#66d4bd] text-white dark:text-[#171B21] disabled:opacity-45"
        >
          {isProcessing ? <Loader2 className="w-4 h-4 animate-spin" /> : <Send className="w-4 h-4" />}
          <span className="hidden sm:inline">Ask</span>
        </button>
      </form>
    </div>
  );
}

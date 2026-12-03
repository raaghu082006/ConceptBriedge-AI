import { Check, CreditCard, Globe2, Loader2, LogOut, Mic, Moon, Pause, Play, RotateCcw, ShieldCheck, Sun, Volume2, VolumeX } from 'lucide-react';
import { useEffect, useState } from 'react';
import type { SubscriptionStatus, SupportedLanguage, VoiceCapabilities } from '../types/learning';
import { fetchVoiceCapabilitiesApi } from '../utils/apiClient';
import type { AuthSession, ThemeMode } from '../utils/uiPreferences';
import {
  findVoiceForLanguage,
  isSecureVoiceContext,
  isSpeechRecognitionSupported,
  LANGUAGE_OPTIONS,
  pauseSpeaking,
  queryMicrophonePermission,
  replayLastSpeech,
  resumeSpeaking,
  speakTextInLanguage,
  stopSpeaking,
  type MicrophonePermissionState,
} from '../utils/voiceEngine';

interface SettingsViewProps {
  session: AuthSession | null;
  subscription?: SubscriptionStatus | null;
  language: SupportedLanguage;
  theme: ThemeMode;
  reducedMotion: boolean;
  onChangeLanguage: (lang: SupportedLanguage) => Promise<void>;
  onOpenPricing: () => void;
  onToggleTheme: () => void;
  onToggleReducedMotion: () => void;
  onSignOut: () => void;
}

const LANGS: SupportedLanguage[] = ['english', 'hindi', 'kannada'];

export function SettingsView({
  session,
  subscription,
  language,
  theme,
  reducedMotion,
  onChangeLanguage,
  onOpenPricing,
  onToggleTheme,
  onToggleReducedMotion,
  onSignOut,
}: SettingsViewProps) {
  const [savingLang, setSavingLang] = useState<SupportedLanguage | null>(null);
  const [statusMessage, setStatusMessage] = useState('');
  const [voiceTestStatus, setVoiceTestStatus] = useState('');
  const [voicePlayState, setVoicePlayState] = useState<'idle' | 'speaking' | 'paused'>('idle');
  const [micPermission, setMicPermission] = useState<MicrophonePermissionState>('unknown');
  const [serverCaps, setServerCaps] = useState<VoiceCapabilities | null>(null);

  useEffect(() => {
    let active = true;
    void queryMicrophonePermission().then((p) => {
      if (active) setMicPermission(p);
    });
    void fetchVoiceCapabilitiesApi()
      .then((c) => {
        if (active) setServerCaps(c);
      })
      .catch(() => {});
    return () => {
      active = false;
      stopSpeaking();
    };
  }, []);

  const recSupported = isSpeechRecognitionSupported();
  const secureCtx = isSecureVoiceContext();
  const voiceStatus = findVoiceForLanguage(language);
  const currentBcp = LANGUAGE_OPTIONS[language].bcp47;
  const serverVoiceName = serverCaps?.voices?.[currentBcp];

  async function handleSelectLanguage(code: SupportedLanguage) {
    setStatusMessage('');
    setSavingLang(code);
    try {
      await onChangeLanguage(code);
      setStatusMessage(`Learning and voice language saved as ${LANGUAGE_OPTIONS[code].nativeLabel}.`);
    } catch (err) {
      setStatusMessage(err instanceof Error ? err.message : 'Unable to save language preference.');
    } finally {
      setSavingLang(null);
    }
  }

  function handleTestVoice() {
    setVoiceTestStatus('');
    const sample = LANGUAGE_OPTIONS[language].sampleGreeting;
    speakTextInLanguage(sample, language, {
      onStart: (source, meta) => {
        setVoicePlayState('speaking');
        setVoiceTestStatus(
          `Playing in ${LANGUAGE_OPTIONS[language].nativeLabel} via ${
            source === 'server' ? 'Google Cloud / Server TTS' : 'Browser Voice'
          }${meta?.voiceUsed ? ` (${meta.voiceUsed})` : ''}...`
        );
      },
      onPause: () => setVoicePlayState('paused'),
      onResume: () => setVoicePlayState('speaking'),
      onEnd: () => {
        setVoicePlayState('idle');
        setVoiceTestStatus(`Playback completed cleanly (${currentBcp}).`);
      },
      onError: (msg) => {
        setVoicePlayState('idle');
        setVoiceTestStatus(msg);
      },
    });
  }

  return (
    <div className="space-y-6 max-w-4xl">
      <div className="border-b border-slate-200 dark:border-[#394553] pb-5">
        <h1 className="font-display text-2xl sm:text-3xl font-bold text-slate-900 dark:text-[#F0F3F6] tracking-tight">
          Settings &amp; Language Preferences
        </h1>
        <p className="text-sm text-slate-600 dark:text-[#A3ADBA] mt-1">
          Configure your persisted learning language, speech voice packs, and Midnight Charcoal workspace appearance.
        </p>
      </div>

      {/* Language Settings */}
      <section className="cb-steel-card rounded-2xl p-6 space-y-4">
        <div className="flex items-start gap-3">
          <Globe2 className="w-5 h-5 text-slate-700 dark:text-[#A8B5C4] mt-0.5" />
          <div>
            <h2 className="font-display text-base font-semibold text-slate-900 dark:text-[#F0F3F6]">
              Learning &amp; Voice Language
            </h2>
            <p className="text-xs text-slate-600 dark:text-[#A3ADBA] mt-0.5">
              Controls AI Tutor responses, concept explanations, quiz feedback, and speech recognition / TTS locale.
            </p>
          </div>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
          {LANGS.map((code) => {
            const meta = LANGUAGE_OPTIONS[code];
            const active = language === code;
            const busy = savingLang === code;
            return (
              <button
                key={code}
                type="button"
                disabled={savingLang !== null}
                onClick={() => void handleSelectLanguage(code)}
                data-testid={`settings-lang-${code}`}
                className={`p-4 rounded-xl border text-left transition-all flex items-start justify-between gap-2 ${
                  active
                    ? 'bg-slate-900 text-white dark:bg-[#313B47] border-slate-800 dark:border-[#A8B5C4]'
                    : 'bg-slate-50 dark:bg-[#20262E] border-slate-200 dark:border-[#394553] text-slate-800 dark:text-[#F0F3F6] hover:border-slate-400 dark:hover:border-[#536273]'
                }`}
              >
                <div>
                  <div className="font-display text-sm font-bold">{meta.nativeLabel}</div>
                  <div
                    className={`text-[11px] font-mono mt-1 ${
                      active ? 'text-slate-300' : 'text-slate-500 dark:text-[#A3ADBA]'
                    }`}
                  >
                    Locale: {meta.bcp47}
                  </div>
                </div>
                {busy ? (
                  <Loader2 className="w-4 h-4 animate-spin shrink-0" />
                ) : active ? (
                  <Check className="w-4 h-4 text-emerald-400 shrink-0" />
                ) : null}
              </button>
            );
          })}
        </div>

        {statusMessage && (
          <div className="text-xs font-medium text-emerald-700 dark:text-emerald-300">
            {statusMessage}
          </div>
        )}

        {/* Separated Voice & TTS Diagnostics */}
        <div
          data-testid="settings-voice-diagnostics"
          className="rounded-xl bg-slate-50 dark:bg-[#20262E] border border-slate-200 dark:border-[#394553] p-4 space-y-3"
        >
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
            <div className="font-semibold text-xs text-slate-800 dark:text-[#F0F3F6] flex items-center gap-2">
              <Mic className="w-3.5 h-3.5 text-[#35BFA0]" />
              <span>Voice &amp; Speech Diagnostics ({LANGUAGE_OPTIONS[language].nativeLabel} · {currentBcp})</span>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              {voicePlayState === 'speaking' && (
                <button
                  type="button"
                  onClick={() => {
                    if (pauseSpeaking()) setVoicePlayState('paused');
                  }}
                  className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg text-xs font-medium border border-[#35BFA0]/40 text-[#35BFA0]"
                >
                  <Pause className="w-3.5 h-3.5" /> Pause
                </button>
              )}
              {voicePlayState === 'paused' && (
                <button
                  type="button"
                  onClick={() => {
                    if (resumeSpeaking()) setVoicePlayState('speaking');
                  }}
                  className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg text-xs font-medium border border-[#35BFA0]/40 text-[#35BFA0]"
                >
                  <Play className="w-3.5 h-3.5" /> Resume
                </button>
              )}
              {voicePlayState !== 'idle' && (
                <button
                  type="button"
                  onClick={() => {
                    stopSpeaking();
                    setVoicePlayState('idle');
                  }}
                  className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg text-xs font-medium border border-rose-500/40 text-rose-500"
                >
                  <VolumeX className="w-3.5 h-3.5" /> Stop
                </button>
              )}
              <button
                type="button"
                onClick={handleTestVoice}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold border border-slate-300 dark:border-[#536273] bg-white dark:bg-[#252D37] text-slate-800 dark:text-[#F0F3F6] hover:border-[#35BFA0]"
              >
                {voicePlayState === 'idle' ? <Volume2 className="w-3.5 h-3.5" /> : <RotateCcw className="w-3.5 h-3.5" />}
                <span>{voicePlayState === 'idle' ? 'Test Voice Output' : 'Replay'}</span>
              </button>
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2.5 text-[11px]">
            <div className="rounded-lg bg-white dark:bg-[#171B21] border border-slate-200 dark:border-[#394553] p-2.5">
              <div className="text-slate-500 dark:text-[#A3ADBA]">Microphone Permission</div>
              <div className="font-semibold text-slate-900 dark:text-[#F0F3F6] mt-0.5 capitalize">
                {micPermission}
              </div>
            </div>
            <div className="rounded-lg bg-white dark:bg-[#171B21] border border-slate-200 dark:border-[#394553] p-2.5">
              <div className="text-slate-500 dark:text-[#A3ADBA]">Speech Recognition</div>
              <div className="font-semibold text-slate-900 dark:text-[#F0F3F6] mt-0.5">
                {recSupported && secureCtx ? `Supported (${currentBcp})` : 'Text input fallback'}
              </div>
            </div>
            <div className="rounded-lg bg-white dark:bg-[#171B21] border border-slate-200 dark:border-[#394553] p-2.5">
              <div className="text-slate-500 dark:text-[#A3ADBA]">Browser Installed Voice</div>
              <div className="font-semibold text-slate-900 dark:text-[#F0F3F6] mt-0.5">
                {voiceStatus.available ? voiceStatus.voice?.name : 'Not installed on OS'}
              </div>
            </div>
            <div className="rounded-lg bg-white dark:bg-[#171B21] border border-slate-200 dark:border-[#394553] p-2.5">
              <div className="text-slate-500 dark:text-[#A3ADBA]">Server TTS Availability</div>
              <div
                className={`font-semibold mt-0.5 ${
                  serverCaps?.configured
                    ? 'text-emerald-700 dark:text-[#35BFA0]'
                    : 'text-amber-700 dark:text-amber-300'
                }`}
              >
                {serverCaps?.configured ? `Available (${serverCaps.provider})` : 'Not configured'}
              </div>
            </div>
            <div className="rounded-lg bg-white dark:bg-[#171B21] border border-slate-200 dark:border-[#394553] p-2.5">
              <div className="text-slate-500 dark:text-[#A3ADBA]">Selected Language Voice</div>
              <div className="font-semibold text-slate-900 dark:text-[#F0F3F6] mt-0.5 font-mono">
                {serverCaps?.configured
                  ? serverVoiceName || currentBcp
                  : voiceStatus.available
                    ? voiceStatus.voice?.name
                    : 'Unavailable (needs Google Cloud TTS)'}
              </div>
            </div>
            <div className="rounded-lg bg-white dark:bg-[#171B21] border border-slate-200 dark:border-[#394553] p-2.5">
              <div className="text-slate-500 dark:text-[#A3ADBA]">Read Aloud Status</div>
              <div
                className={`font-semibold mt-0.5 ${
                  serverCaps?.configured || voiceStatus.available
                    ? 'text-emerald-700 dark:text-[#35BFA0]'
                    : 'text-amber-700 dark:text-amber-300'
                }`}
              >
                {serverCaps?.configured
                  ? `Available through ${serverCaps.provider === 'google_cloud' ? 'Google Cloud TTS' : serverCaps.provider}`
                  : voiceStatus.available
                    ? 'Available via browser voice'
                    : 'Text mode (configure server TTS)'}
              </div>
            </div>
          </div>

          {!serverCaps?.configured && serverCaps?.message && (
            <div className="text-[11px] text-slate-500 dark:text-[#A3ADBA]">
              {serverCaps.message}
            </div>
          )}
          {voiceTestStatus && (
            <div className="text-xs text-slate-800 dark:text-[#F0F3F6] font-medium">
              {voiceTestStatus}
            </div>
          )}
          {void replayLastSpeech}
        </div>
      </section>

      {/* Appearance & Accessibility */}
      <section className="cb-steel-card rounded-2xl p-6 space-y-4">
        <h2 className="font-display text-base font-semibold text-slate-900 dark:text-[#F0F3F6]">
          Appearance &amp; Motion
        </h2>
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <button
            type="button"
            onClick={onToggleTheme}
            className="flex items-center justify-between p-4 rounded-xl bg-slate-50 dark:bg-[#20262E] border border-slate-200 dark:border-[#394553] text-left"
          >
            <div>
              <div className="text-sm font-semibold text-slate-900 dark:text-[#F0F3F6]">
                Theme Mode
              </div>
              <div className="text-xs text-slate-500 dark:text-[#A3ADBA]">
                {theme === 'dark' ? 'Midnight Charcoal & Cool Steel (Default)' : 'Clean Light Mode'}
              </div>
            </div>
            {theme === 'dark' ? (
              <Moon className="w-5 h-5 text-[#A8B5C4]" />
            ) : (
              <Sun className="w-5 h-5 text-amber-500" />
            )}
          </button>

          <button
            type="button"
            onClick={onToggleReducedMotion}
            className="flex items-center justify-between p-4 rounded-xl bg-slate-50 dark:bg-[#20262E] border border-slate-200 dark:border-[#394553] text-left"
          >
            <div>
              <div className="text-sm font-semibold text-slate-900 dark:text-[#F0F3F6]">
                Reduced Motion
              </div>
              <div className="text-xs text-slate-500 dark:text-[#A3ADBA]">
                Minimize 3D &amp; page transition animations
              </div>
            </div>
            <span className="px-2.5 py-1 rounded-md text-xs font-mono font-semibold bg-slate-200 dark:bg-[#252D37] text-slate-800 dark:text-[#F0F3F6]">
              {reducedMotion ? 'ON' : 'OFF'}
            </span>
          </button>
        </div>
      </section>

      {/* Subscription & Plan Quick Link */}
      <section className="cb-steel-card rounded-2xl p-6 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div className="space-y-1">
          <div className="text-xs font-semibold uppercase tracking-wider text-slate-500 dark:text-[#A3ADBA] flex items-center gap-1.5">
            <CreditCard className="w-4 h-4 text-[#55C7B0]" />
            Subscription &amp; Billing
          </div>
          <div className="text-sm font-bold text-slate-900 dark:text-[#F0F3F6]">
            {subscription?.planName || (session?.isDemo ? 'Demo Workspace Sandbox' : '15-Day Free Trial')}
            {subscription?.isTrial ? ` · ${subscription.trialDaysRemaining} day(s) remaining` : ''}
          </div>
          <p className="text-xs text-slate-600 dark:text-[#A3ADBA]">
            {subscription?.policyExplanation || 'View plans, upgrade options, billing history, or cancel anytime.'}
          </p>
        </div>
        <button
          type="button"
          onClick={onOpenPricing}
          data-testid="settings-open-pricing"
          className="inline-flex items-center gap-2 px-4 py-2 rounded-xl text-xs font-semibold bg-slate-900 hover:bg-slate-800 dark:bg-[#55C7B0] dark:hover:bg-[#66d4bd] text-white dark:text-[#171B21] shrink-0"
        >
          <CreditCard className="w-3.5 h-3.5" />
          <span>Manage Subscription</span>
        </button>
      </section>

      {/* Account Info */}
      <section className="cb-steel-card rounded-2xl p-6 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div className="space-y-1">
          <div className="text-xs font-semibold uppercase tracking-wider text-slate-500 dark:text-[#A3ADBA] flex items-center gap-1.5">
            <ShieldCheck className="w-4 h-4 text-emerald-500" />
            {session?.isDemo ? 'Isolated Demo Workspace' : 'Authenticated Student Workspace'}
          </div>
          <div className="text-base font-bold text-slate-900 dark:text-[#F0F3F6]">
            {session?.name || 'Student'}
          </div>
          <div className="text-xs text-slate-600 dark:text-[#A3ADBA]">{session?.email}</div>
        </div>

        <button
          type="button"
          onClick={onSignOut}
          data-testid="settings-signout-button"
          className="inline-flex items-center gap-2 px-4 py-2 rounded-xl text-xs font-semibold bg-rose-600/10 hover:bg-rose-600/20 text-rose-600 dark:text-rose-400 border border-rose-500/30"
        >
          <LogOut className="w-4 h-4" />
          <span>{session?.isDemo ? 'Exit Demo' : 'Sign Out'}</span>
        </button>
      </section>
    </div>
  );
}

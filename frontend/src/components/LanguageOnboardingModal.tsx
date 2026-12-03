import {
  AlertTriangle,
  ArrowLeft,
  Check,
  Globe2,
  Loader2,
  Mic,
  Sparkles,
  XCircle,
} from 'lucide-react';
import { useState } from 'react';
import type { SupportedLanguage } from '../types/learning';
import { LANGUAGE_OPTIONS } from '../utils/voiceEngine';
import { BrandMark } from './BrandMark';

interface LanguageOnboardingModalProps {
  isOpen: boolean;
  studentName: string;
  studentEmail?: string;
  isDemo?: boolean;
  initialLanguage?: SupportedLanguage | null;
  onConfirmLanguage: (lang: SupportedLanguage) => Promise<void>;
  onCancelSetup: () => Promise<void> | void;
}

const ORDERED_LANGS: SupportedLanguage[] = ['english', 'hindi', 'kannada'];

export function LanguageOnboardingModal({
  isOpen,
  studentName,
  studentEmail,
  isDemo = false,
  initialLanguage,
  onConfirmLanguage,
  onCancelSetup,
}: LanguageOnboardingModalProps) {
  const [selected, setSelected] = useState<SupportedLanguage>(initialLanguage || 'english');
  const [isSaving, setIsSaving] = useState(false);
  const [isCancelling, setIsCancelling] = useState(false);
  const [error, setError] = useState('');

  if (!isOpen) return null;

  const busy = isSaving || isCancelling;

  async function handleSave() {
    if (busy) return;
    setError('');
    setIsSaving(true);
    try {
      await onConfirmLanguage(selected);
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : 'Unable to save your language preference. Please retry or cancel setup.'
      );
    } finally {
      setIsSaving(false);
    }
  }

  async function handleCancelOrBack() {
    if (busy) return;
    setError('');
    setIsCancelling(true);
    try {
      await onCancelSetup();
    } finally {
      setIsCancelling(false);
    }
  }

  const selectedMeta = LANGUAGE_OPTIONS[selected];

  return (
    <div
      data-testid="language-onboarding-modal"
      className="min-h-screen w-full bg-[#F3F5F8] dark:bg-[#171B21] text-[#171B21] dark:text-[#F0F3F6] cb-neural-grid flex flex-col justify-between p-4 sm:p-8"
      role="region"
      aria-labelledby="language-onboarding-title"
    >
      {/* Top Bar with Back to Login */}
      <header className="w-full max-w-3xl mx-auto flex items-center justify-between gap-3">
        <BrandMark size={32} compact />
        <button
          type="button"
          disabled={busy}
          onClick={() => void handleCancelOrBack()}
          data-testid="back-to-login-button"
          className="inline-flex items-center gap-1.5 px-3.5 py-2 text-xs font-semibold rounded-xl border border-slate-300 dark:border-[#394553] bg-white dark:bg-[#20262E] text-slate-700 dark:text-[#A8B5C4] hover:border-slate-500 dark:hover:text-[#F0F3F6] disabled:opacity-50"
        >
          <ArrowLeft className="w-3.5 h-3.5" aria-hidden="true" />
          <span>Back to Login</span>
        </button>
      </header>

      {/* Main Centered Language Setup Card */}
      <main className="w-full max-w-3xl mx-auto my-auto py-6">
        <div className="cb-steel-card rounded-2xl p-6 sm:p-8 space-y-6 shadow-2xl border border-slate-200 dark:border-[#394553]">
          <div className="flex items-start gap-4 border-b border-slate-200 dark:border-[#394553] pb-5">
            <div className="w-12 h-12 rounded-xl bg-slate-100 dark:bg-[#20262E] border border-slate-300 dark:border-[#536273] flex items-center justify-center shrink-0">
              <Globe2 className="w-6 h-6 text-slate-800 dark:text-[#A8B5C4]" aria-hidden="true" />
            </div>
            <div className="min-w-0">
              <div className="flex flex-wrap items-center gap-2">
                <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-600 dark:text-[#A8B5C4]">
                  Mandatory Learning Language Setup
                </span>
                {isDemo && (
                  <span className="px-2 py-0.5 rounded text-[10px] font-mono bg-amber-500/15 text-amber-700 dark:text-amber-300 border border-amber-500/30">
                    Demo Account
                  </span>
                )}
              </div>
              <h1
                id="language-onboarding-title"
                className="font-display text-xl sm:text-2xl font-bold text-slate-900 dark:text-[#F0F3F6] mt-1"
              >
                Welcome, {studentName}. Choose your learning language
              </h1>
              <p className="text-xs sm:text-sm text-slate-600 dark:text-[#A3ADBA] mt-1.5 leading-relaxed">
                {studentEmail ? `${studentEmail} · ` : ''}
                Your choice controls AI Tutor answers, concept explanations, quiz feedback, speech
                recognition, and spoken voice replies. You can change this anytime in Settings.
              </p>
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3.5">
            {ORDERED_LANGS.map((code) => {
              const meta = LANGUAGE_OPTIONS[code];
              const active = selected === code;
              return (
                <button
                  key={code}
                  type="button"
                  disabled={busy}
                  data-testid={`lang-option-${code}`}
                  aria-pressed={active}
                  onClick={() => {
                    setSelected(code);
                    setError('');
                  }}
                  className={`text-left rounded-xl p-4 border transition-all flex flex-col justify-between gap-3 ${
                    active
                      ? 'bg-slate-900 text-white dark:bg-[#313B47] border-slate-900 dark:border-[#A8B5C4] shadow-md ring-1 ring-slate-900 dark:ring-[#A8B5C4]'
                      : 'bg-slate-50 dark:bg-[#20262E] border-slate-200 dark:border-[#394553] hover:border-slate-400 dark:hover:border-[#536273] text-slate-900 dark:text-[#F0F3F6]'
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span
                      className={`px-2 py-0.5 rounded text-[11px] font-mono font-semibold ${
                        active
                          ? 'bg-white/15 text-white'
                          : 'bg-slate-200 dark:bg-[#252D37] text-slate-700 dark:text-[#A8B5C4]'
                      }`}
                    >
                      {meta.bcp47}
                    </span>
                    {active && (
                      <span className="inline-flex items-center gap-1 text-[11px] font-semibold text-emerald-400">
                        <Check className="w-3.5 h-3.5" aria-hidden="true" />
                        Selected
                      </span>
                    )}
                  </div>
                  <div>
                    <div className="font-display text-base font-bold">{meta.nativeLabel}</div>
                    <p
                      className={`text-xs mt-1 leading-relaxed ${
                        active ? 'text-slate-200' : 'text-slate-600 dark:text-[#A3ADBA]'
                      }`}
                    >
                      {meta.sampleGreeting}
                    </p>
                  </div>
                </button>
              );
            })}
          </div>

          <div className="flex flex-wrap items-center justify-between gap-3 text-xs text-slate-600 dark:text-[#A3ADBA] bg-slate-50 dark:bg-[#20262E] border border-slate-200 dark:border-[#394553] rounded-xl px-4 py-3">
            <div className="flex items-center gap-2.5">
              <Mic className="w-4 h-4 text-slate-700 dark:text-[#A8B5C4] shrink-0" aria-hidden="true" />
              <span>
                Selected:{' '}
                <strong className="text-slate-900 dark:text-[#F0F3F6]">
                  {selectedMeta.nativeLabel} ({selectedMeta.bcp47})
                </strong>
              </span>
            </div>
            <span className="text-[11px]">
              PDF, PPT/PPTX &amp; image extraction stay 100% local without LLMs.
            </span>
          </div>

          {error && (
            <div
              role="alert"
              data-testid="language-onboarding-error"
              className="flex items-start gap-2 p-3.5 rounded-xl bg-rose-50 dark:bg-rose-950/50 border border-rose-300 dark:border-rose-700/60 text-xs text-rose-700 dark:text-rose-200"
            >
              <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5" aria-hidden="true" />
              <span>{error}</span>
            </div>
          )}

          <div className="flex flex-col-reverse sm:flex-row sm:items-center justify-between gap-3 pt-1">
            <button
              type="button"
              disabled={busy}
              onClick={() => void handleCancelOrBack()}
              data-testid="cancel-language-setup-button"
              className="inline-flex items-center justify-center gap-2 px-4 py-2.5 text-xs font-semibold rounded-xl border border-slate-300 dark:border-[#394553] text-slate-700 dark:text-[#A8B5C4] bg-white dark:bg-[#20262E] hover:bg-slate-50 dark:hover:bg-[#252D37] disabled:opacity-50"
            >
              {isCancelling ? (
                <Loader2 className="w-3.5 h-3.5 animate-spin" aria-hidden="true" />
              ) : (
                <XCircle className="w-3.5 h-3.5" aria-hidden="true" />
              )}
              <span>Cancel Setup</span>
            </button>

            <button
              type="button"
              disabled={busy}
              onClick={() => void handleSave()}
              data-testid="confirm-language-button"
              className="inline-flex items-center justify-center gap-2 px-5 py-2.5 text-sm font-semibold rounded-xl bg-slate-900 hover:bg-slate-800 dark:bg-[#A8B5C4] dark:hover:bg-[#F0F3F6] text-white dark:text-[#171B21] transition-colors disabled:opacity-60"
            >
              {isSaving ? (
                <>
                  <Loader2 className="w-4 h-4 animate-spin" aria-hidden="true" />
                  <span>Saving Preference...</span>
                </>
              ) : (
                <>
                  <Sparkles className="w-4 h-4" aria-hidden="true" />
                  <span>Continue in {selectedMeta.label}</span>
                </>
              )}
            </button>
          </div>
        </div>
      </main>

      <footer className="w-full max-w-3xl mx-auto text-center text-[11px] text-slate-500 dark:text-[#7D8B99]">
        Cancelling setup clears the current session and returns to login without bypassing language configuration.
      </footer>
    </div>
  );
}

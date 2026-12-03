import { ArrowRight, Globe2, ShieldCheck, Sparkles } from 'lucide-react';
import { motion } from 'motion/react';
import { lazy, Suspense, useEffect, useState } from 'react';
import type { SubscriptionStatus, SupportedLanguage } from '../types/learning';
import { LANGUAGE_OPTIONS } from '../utils/voiceEngine';
import { BrandMark } from './BrandMark';

const AuthTransition3D = lazy(() => import('./three/AuthTransition3D'));

interface WelcomeScreenProps {
  studentName: string;
  isFirstTime: boolean;
  isDemo?: boolean;
  language: SupportedLanguage;
  subscription?: SubscriptionStatus | null;
  reducedMotion: boolean;
  onContinue: () => void;
}

export function WelcomeScreen({
  studentName,
  isFirstTime,
  isDemo = false,
  language,
  subscription,
  reducedMotion,
  onContinue,
}: WelcomeScreenProps) {
  const [secondsLeft, setSecondsLeft] = useState(4);
  const [pausedAuto, setPausedAuto] = useState(reducedMotion);

  useEffect(() => {
    if (pausedAuto) return;
    if (secondsLeft <= 0) {
      onContinue();
      return;
    }
    const timer = window.setTimeout(() => setSecondsLeft((s) => s - 1), 1000);
    return () => window.clearTimeout(timer);
  }, [secondsLeft, pausedAuto, onContinue]);

  const langMeta = LANGUAGE_OPTIONS[language];

  return (
    <div
      data-testid="welcome-transition-screen"
      className="min-h-screen w-full bg-[#F3F5F8] dark:bg-[#171B21] text-[#171B21] dark:text-[#F0F3F6] cb-neural-grid relative flex items-center justify-center p-6 overflow-hidden"
    >
      <Suspense fallback={null}>
        <AuthTransition3D reducedMotion={reducedMotion} variant="welcome" />
      </Suspense>

      <motion.div
        initial={reducedMotion ? false : { opacity: 0, y: 14, scale: 0.98 }}
        animate={{ opacity: 1, y: 0, scale: 1 }}
        transition={{ duration: 0.35 }}
        className="relative z-10 w-full max-w-xl cb-glass-panel border border-slate-200 dark:border-[#394553] rounded-3xl p-7 sm:p-10 text-center space-y-6 shadow-2xl"
      >
        <div className="flex justify-center">
          <div className="p-3 rounded-2xl bg-slate-100 dark:bg-[#20262E] border border-slate-200 dark:border-[#536273] shadow-sm">
            <BrandMark size={48} subtitle="Structured Mastery Platform" />
          </div>
        </div>

        <div className="space-y-2.5">
          <div className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-[#35BFA0]/15 border border-[#35BFA0]/35 text-xs font-semibold text-[#19997C] dark:text-[#35BFA0]">
            <Sparkles className="w-3.5 h-3.5" aria-hidden="true" />
            <span>{isFirstTime ? 'Workspace Ready' : 'Session Authenticated'}</span>
          </div>

          <h1 className="font-display text-2xl sm:text-3xl font-bold tracking-tight text-slate-950 dark:text-[#F0F3F6]">
            {isFirstTime
              ? `Welcome to your learning journey, ${studentName}!`
              : `Welcome back, ${studentName}!`}
          </h1>
          <p className="text-sm text-slate-600 dark:text-[#A3ADBA] leading-relaxed">
            {isFirstTime
              ? 'Your ConceptBridge AI workspace, 3D knowledge graphs, and adaptive tools are ready.'
              : 'Welcome back to ConceptBridge AI. Your next learning milestone starts here.'}
          </p>
        </div>

        <div className="flex flex-wrap items-center justify-center gap-2.5 text-xs">
          <span className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-white dark:bg-[#20262E] border border-slate-200 dark:border-[#394553] text-slate-700 dark:text-[#F0F3F6]">
            <Globe2 className="w-3.5 h-3.5 text-[#35BFA0]" aria-hidden="true" />
            <span>Language: {langMeta.nativeLabel}</span>
          </span>

          {isDemo ? (
            <span className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-amber-500/15 border border-amber-500/35 text-amber-800 dark:text-amber-200 font-medium">
              Demo Sandbox Active
            </span>
          ) : subscription?.isTrial ? (
            <span className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-[#35BFA0]/15 border border-[#35BFA0]/35 text-[#19997C] dark:text-[#35BFA0] font-medium">
              <ShieldCheck className="w-3.5 h-3.5" aria-hidden="true" />
              {subscription.trialDaysRemaining} days left in Free Trial
            </span>
          ) : subscription ? (
            <span className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-white dark:bg-[#20262E] border border-slate-200 dark:border-[#394553] text-slate-700 dark:text-[#A8B5C4]">
              Plan: {subscription.planName}
            </span>
          ) : null}
        </div>

        <div className="flex flex-col sm:flex-row items-center justify-center gap-3 pt-2">
          <button
            type="button"
            data-testid="welcome-continue-dashboard"
            onClick={onContinue}
            className="w-full sm:w-auto inline-flex items-center justify-center gap-2 px-6 py-3 rounded-xl text-sm font-semibold bg-slate-900 hover:bg-slate-800 dark:bg-[#35BFA0] dark:hover:bg-[#47d1b2] text-white dark:text-[#171B21] shadow-lg transition-all"
          >
            <span>Continue to Dashboard</span>
            <ArrowRight className="w-4 h-4" aria-hidden="true" />
          </button>

          {!pausedAuto && (
            <button
              type="button"
              onClick={() => setPausedAuto(true)}
              className="text-xs font-medium text-slate-500 dark:text-[#A3ADBA] hover:underline"
            >
              Entering in {secondsLeft}s · Stay here
            </button>
          )}
        </div>
      </motion.div>
    </div>
  );
}

import { ArrowLeft, CheckCircle2 } from 'lucide-react';
import { motion } from 'motion/react';
import { lazy, Suspense, useEffect, useState } from 'react';
import { BrandMark } from './BrandMark';

const AuthTransition3D = lazy(() => import('./three/AuthTransition3D'));

interface ThankYouScreenProps {
  wasDemo?: boolean;
  reducedMotion: boolean;
  onReturnToLogin: () => void;
}

export function ThankYouScreen({
  wasDemo = false,
  reducedMotion,
  onReturnToLogin,
}: ThankYouScreenProps) {
  const [secondsLeft, setSecondsLeft] = useState(5);
  const [stayHere, setStayHere] = useState(false);

  useEffect(() => {
    if (stayHere || reducedMotion) return;
    if (secondsLeft <= 0) {
      onReturnToLogin();
      return;
    }
    const timer = window.setTimeout(() => setSecondsLeft((s) => s - 1), 1000);
    return () => window.clearTimeout(timer);
  }, [secondsLeft, stayHere, reducedMotion, onReturnToLogin]);

  return (
    <div
      data-testid="thank-you-logout-screen"
      className="min-h-screen w-full bg-[#F3F5F8] dark:bg-[#171B21] text-[#171B21] dark:text-[#F0F3F6] cb-neural-grid relative flex items-center justify-center p-6 overflow-hidden"
    >
      <Suspense fallback={null}>
        <AuthTransition3D reducedMotion={reducedMotion} variant="goodbye" />
      </Suspense>

      <motion.div
        initial={reducedMotion ? false : { opacity: 0, y: 12, scale: 0.98 }}
        animate={{ opacity: 1, y: 0, scale: 1 }}
        transition={{ duration: 0.3 }}
        className="relative z-10 w-full max-w-lg cb-glass-panel border border-slate-200 dark:border-[#394553] rounded-3xl p-7 sm:p-10 text-center space-y-6 shadow-2xl"
      >
        <div className="flex justify-center">
          <div className="p-3 rounded-2xl bg-slate-100 dark:bg-[#20262E] border border-slate-200 dark:border-[#536273]">
            <BrandMark size={44} />
          </div>
        </div>

        <div className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-emerald-500/15 border border-emerald-500/35 text-xs font-semibold text-emerald-700 dark:text-emerald-300">
          <CheckCircle2 className="w-3.5 h-3.5" aria-hidden="true" />
          <span>{wasDemo ? 'Demo session closed cleanly' : 'Signed out & session cleared'}</span>
        </div>

        <div className="space-y-2">
          <h1 className="font-display text-2xl sm:text-3xl font-bold text-slate-950 dark:text-[#F0F3F6]">
            Thank You for Learning with ConceptBridge AI
          </h1>
          <p className="text-sm text-slate-600 dark:text-[#A3ADBA] leading-relaxed">
            Keep building your knowledge. We&apos;ll be here when you return.
          </p>
        </div>

        <div className="flex flex-col sm:flex-row items-center justify-center gap-3 pt-2">
          <button
            type="button"
            data-testid="return-to-login-button"
            onClick={onReturnToLogin}
            className="w-full sm:w-auto inline-flex items-center justify-center gap-2 px-6 py-3 rounded-xl text-sm font-semibold bg-slate-900 hover:bg-slate-800 dark:bg-[#35BFA0] dark:hover:bg-[#47d1b2] text-white dark:text-[#171B21] shadow-md transition-all"
          >
            <ArrowLeft className="w-4 h-4" aria-hidden="true" />
            <span>Return to Sign In</span>
          </button>

          {!stayHere && !reducedMotion && (
            <button
              type="button"
              onClick={() => setStayHere(true)}
              className="text-xs font-medium text-slate-500 dark:text-[#A3ADBA] hover:underline"
            >
              Returning in {secondsLeft}s · Pause
            </button>
          )}
        </div>
      </motion.div>
    </div>
  );
}

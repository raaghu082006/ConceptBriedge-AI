import { motion } from 'motion/react';
import { BrandMark } from './BrandMark';

interface AppLoadingScreenProps {
  reducedMotion: boolean;
}

export function AppLoadingScreen({ reducedMotion }: AppLoadingScreenProps) {
  return (
    <div
      data-testid="app-loading-screen"
      className="fixed inset-0 z-50 flex flex-col items-center justify-center bg-[#F3F5F8] dark:bg-[#171B21] cb-neural-grid px-6"
      role="status"
      aria-live="polite"
      aria-label="Initializing ConceptBridge AI workspace"
    >
      <motion.div
        initial={reducedMotion ? false : { opacity: 0, scale: 0.96 }}
        animate={{ opacity: 1, scale: 1 }}
        transition={{ duration: 0.25 }}
        className="flex flex-col items-center gap-5"
      >
        <div className="relative flex items-center justify-center">
          {!reducedMotion && (
            <motion.div
              aria-hidden="true"
              className="absolute -inset-4 rounded-2xl bg-[#536273]/25 blur-xl"
              animate={{ opacity: [0.45, 0.85, 0.45], scale: [0.96, 1.06, 0.96] }}
              transition={{ duration: 1.8, repeat: Infinity, ease: 'easeInOut' }}
            />
          )}
          <div className="relative px-5 py-4 rounded-2xl border border-slate-200 dark:border-[#394553] bg-white dark:bg-[#20262E] shadow-lg">
            <BrandMark size={42} subtitle="Adaptive Neural Learning Engine" />
          </div>
        </div>

        {/* Progress pulse bar */}
        <div className="w-56 space-y-2 text-center">
          <div className="h-1 w-full rounded-full bg-slate-200 dark:bg-[#252D37] overflow-hidden">
            {reducedMotion ? (
              <div className="h-full w-2/3 bg-[#A8B5C4] rounded-full" />
            ) : (
              <motion.div
                className="h-full w-1/2 rounded-full bg-[#A8B5C4]"
                initial={{ x: '-100%' }}
                animate={{ x: '200%' }}
                transition={{ duration: 0.95, repeat: Infinity, ease: 'easeInOut' }}
              />
            )}
          </div>
          <p className="text-xs font-medium text-slate-600 dark:text-[#A3ADBA]">
            Synchronizing knowledge graphs &amp; study workspace...
          </p>
        </div>
      </motion.div>
    </div>
  );
}

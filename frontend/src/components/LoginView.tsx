import {
  AlertCircle,
  CheckCircle2,
  Compass,
  CreditCard,
  Eye,
  EyeOff,
  HelpCircle,
  KeyRound,
  Loader2,
  Lock,
  Mail,
  Moon,
  ShieldCheck,
  Sparkles,
  Sun,
  User,
  X,
} from 'lucide-react';
import { motion } from 'motion/react';
import { lazy, Suspense, useState } from 'react';
import type { Subject, SubscriptionStatus } from '../types/learning';
import {
  forgotPasswordApi,
  loginAccount,
  loginDemoAccount,
  registerAccount,
} from '../utils/apiClient';
import type { AuthSession, ThemeMode } from '../utils/uiPreferences';
import { BrandMark } from './BrandMark';
import { PricingView } from './PricingView';

const Brain = lazy(() => import('./three/Brain'));

interface LoginViewProps {
  theme: ThemeMode;
  reducedMotion: boolean;
  onToggleTheme: () => void;
  onToggleReducedMotion: () => void;
  onSignIn: (
    session: AuthSession,
    subjects: Subject[],
    meta?: { isFirstTime?: boolean; subscription?: SubscriptionStatus | null }
  ) => void;
}

const FORMULA_CARDS = [
  { formula: 'E = mc²', label: 'Physics', pos: 'top-6 left-6' },
  { formula: '∫ₐᵇ f(x) dx', label: 'Calculus', pos: 'top-20 right-6' },
  { formula: 'O(n log n)', label: 'Algorithms', pos: 'bottom-24 left-6' },
  { formula: 'ΔG = ΔH - TΔS', label: 'Thermodynamics', pos: 'bottom-8 right-6' },
];

export function LoginView({
  theme,
  reducedMotion,
  onToggleTheme,
  onToggleReducedMotion,
  onSignIn,
}: LoginViewProps) {
  const [mode, setMode] = useState<'signin' | 'signup' | 'forgot'>('signin');
  const [fullName, setFullName] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [showConfirmPassword, setShowConfirmPassword] = useState(false);
  const [rememberMe, setRememberMe] = useState(true);
  const [acceptedTerms, setAcceptedTerms] = useState(true);
  const [formError, setFormError] = useState('');
  const [recoveryNotice, setRecoveryNotice] = useState('');
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [isStartingDemo, setIsStartingDemo] = useState(false);
  const [showPricingModal, setShowPricingModal] = useState(false);

  const busy = isSubmitting || isStartingDemo;

  function switchMode(nextMode: 'signin' | 'signup' | 'forgot') {
    setMode(nextMode);
    setFormError('');
    setRecoveryNotice('');
  }

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (busy) return;
    setFormError('');
    setRecoveryNotice('');

    const cleanEmail = email.trim();
    const emailPattern = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
    if (!cleanEmail || !emailPattern.test(cleanEmail)) {
      setFormError('Please enter a valid email address.');
      return;
    }

    if (mode === 'forgot') {
      setIsSubmitting(true);
      try {
        const res = await forgotPasswordApi(cleanEmail);
        setRecoveryNotice(res.message);
      } catch (err) {
        setFormError(
          err instanceof Error
            ? err.message
            : 'Automated email recovery is not configured on this server.'
        );
      } finally {
        setIsSubmitting(false);
      }
      return;
    }

    if (mode === 'signup') {
      if (fullName.trim().length < 2) {
        setFormError('Please enter your full name (at least 2 characters).');
        return;
      }
      if (password.length < 8) {
        setFormError('Password must be at least 8 characters long.');
        return;
      }
      if (password !== confirmPassword) {
        setFormError('Password and Confirm Password do not match.');
        return;
      }
      if (!acceptedTerms) {
        setFormError('Please agree to the Student Terms & Privacy Policy before creating an account.');
        return;
      }
    } else if (!password) {
      setFormError('Please enter your password.');
      return;
    }

    setIsSubmitting(true);
    try {
      const result =
        mode === 'signup'
          ? await registerAccount({
              name: fullName.trim(),
              email: cleanEmail,
              password,
              rememberMe,
            })
          : await loginAccount({
              email: cleanEmail,
              password,
              rememberMe,
            });

      onSignIn(
        {
          id: result.user.id,
          name: result.user.name,
          email: result.user.email,
          isDemo: Boolean(result.user.isDemo),
          preferredLanguage: result.user.preferredLanguage ?? null,
          languageOnboarded: Boolean(result.user.languageOnboarded),
          rememberMe,
          signedInAt: new Date().toISOString(),
        },
        result.subjects,
        {
          isFirstTime: mode === 'signup',
          subscription: result.subscription ?? null,
        }
      );
    } catch (err) {
      setFormError(err instanceof Error ? err.message : 'Unable to authenticate.');
    } finally {
      setIsSubmitting(false);
    }
  }

  async function handleDemoSignIn() {
    if (busy) return;
    setFormError('');
    setRecoveryNotice('');
    setIsStartingDemo(true);
    try {
      const result = await loginDemoAccount();
      onSignIn(
        {
          id: result.user.id,
          name: result.user.name,
          email: result.user.email,
          isDemo: true,
          preferredLanguage: result.user.preferredLanguage ?? 'english',
          languageOnboarded: result.user.languageOnboarded ?? true,
          rememberMe: false,
          signedInAt: new Date().toISOString(),
        },
        result.subjects,
        {
          isFirstTime: false,
          subscription: result.subscription ?? null,
        }
      );
    } catch (err) {
      setFormError(err instanceof Error ? err.message : 'Unable to start demo workspace.');
    } finally {
      setIsStartingDemo(false);
    }
  }

  return (
    <div
      data-testid="login-page"
      className="min-h-screen w-full bg-[#F3F5F8] dark:bg-[#171B21] text-[#171B21] dark:text-[#F0F3F6] grid grid-cols-1 lg:grid-cols-12 relative overflow-x-hidden"
    >
      {/* Top-right theme & motion controls */}
      <div className="fixed top-4 right-4 z-30 flex items-center gap-2">
        <button
          type="button"
          onClick={onToggleReducedMotion}
          aria-pressed={reducedMotion}
          className="px-2.5 py-1.5 text-xs font-medium rounded-lg border border-slate-300 dark:border-[#394553] bg-white/95 dark:bg-[#20262E]/95 text-slate-700 dark:text-[#F0F3F6] hover:border-slate-500 transition-colors"
        >
          {reducedMotion ? 'Motion: Reduced' : 'Motion: Full'}
        </button>
        <button
          type="button"
          onClick={onToggleTheme}
          aria-label={`Switch to ${theme === 'dark' ? 'light' : 'dark'} theme`}
          data-testid="login-theme-toggle"
          className="p-2 rounded-lg border border-slate-300 dark:border-[#394553] bg-white/95 dark:bg-[#20262E]/95 text-slate-700 dark:text-[#A8B5C4] hover:border-slate-500 transition-colors"
        >
          {theme === 'dark' ? (
            <Sun className="w-4 h-4" aria-hidden="true" />
          ) : (
            <Moon className="w-4 h-4" aria-hidden="true" />
          )}
        </button>
      </div>

      {/* LEFT SECTION: Immersive 3D Midnight Charcoal Hero */}
      <section className="lg:col-span-6 xl:col-span-7 relative min-h-[340px] lg:min-h-screen bg-[#171B21] text-[#F0F3F6] flex flex-col justify-between overflow-hidden border-b lg:border-b-0 lg:border-r border-[#394553]">
        <div
          aria-hidden="true"
          className="absolute inset-0 bg-[radial-gradient(circle_at_30%_30%,rgba(83,98,115,0.28),transparent_56%),radial-gradient(circle_at_75%_65%,rgba(168,181,196,0.12),transparent_52%)]"
        />

        <div className="relative z-10 px-6 sm:px-10 pt-7 flex items-center justify-between">
          <BrandMark size={36} subtitle="Adaptive AI Learning Platform" />
          <span className="hidden sm:inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-[#20262E]/90 border border-[#394553] text-[11px] font-medium text-[#A8B5C4]">
            <ShieldCheck className="w-3.5 h-3.5 text-emerald-400" aria-hidden="true" />
            Isolated Student Workspaces
          </span>
        </div>

        {/* Interactive 3D Brain */}
        <div className="relative flex-1 min-h-[280px] lg:min-h-[480px]">
          <Suspense
            fallback={
              <div className="w-full h-full flex items-center justify-center text-xs text-[#A8B5C4]">
                Loading 3D neural environment...
              </div>
            }
          >
            <Brain theme="dark" reducedMotion={reducedMotion} />
          </Suspense>

          {FORMULA_CARDS.map((card, i) => (
            <motion.div
              key={card.formula}
              initial={reducedMotion ? false : { opacity: 0, y: 10 }}
              animate={
                reducedMotion
                  ? { opacity: 1 }
                  : {
                      opacity: 1,
                      y: [0, i % 2 === 0 ? -5 : 5, 0],
                    }
              }
              transition={
                reducedMotion
                  ? { duration: 0.1 }
                  : {
                      opacity: { duration: 0.45, delay: 0.15 * i },
                      y: { duration: 4.5 + i * 0.6, repeat: Infinity, ease: 'easeInOut' },
                    }
              }
              className={`hidden sm:flex flex-col pointer-events-none absolute ${card.pos} px-3.5 py-2 rounded-xl bg-[#20262E]/95 border border-[#394553] shadow-lg`}
            >
              <span className="font-mono text-xs font-semibold text-[#F0F3F6]">{card.formula}</span>
              <span className="text-[10px] text-[#A8B5C4] mt-0.5">{card.label}</span>
            </motion.div>
          ))}
        </div>

        <div className="relative z-10 px-6 sm:px-10 pb-8 pt-4 bg-gradient-to-t from-[#171B21] via-[#171B21]/92 to-transparent">
          <div className="max-w-xl space-y-2.5">
            <div className="inline-flex items-center gap-1.5 text-xs font-medium text-[#A8B5C4]">
              <Sparkles className="w-3.5 h-3.5" aria-hidden="true" />
              <span>Midnight Charcoal · Structured Mastery Engine</span>
            </div>
            <h1 className="font-display text-2xl sm:text-3xl font-bold text-[#F0F3F6] tracking-tight">
              Bridge foundational concept gaps with clarity.
            </h1>
            <p className="text-xs sm:text-sm text-[#A3ADBA] leading-relaxed">
              Interactive 3D knowledge graphs, local PDF/PPTX/image extraction, English/Hindi/Kannada AI voice tutoring, deterministic practice quizzes, and spaced revision.
            </p>
          </div>
        </div>
      </section>

      {/* RIGHT SECTION: Option A (Student Auth) & Option B (Explore Demo) */}
      <section className="lg:col-span-6 xl:col-span-5 flex items-center justify-center p-5 sm:p-8 lg:p-10 cb-neural-grid">
        <div className="w-full max-w-md space-y-5">
          {/* Option A: Authenticated Student Account */}
          <motion.div
            initial={reducedMotion ? false : { opacity: 0, y: 12 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.3 }}
            className="cb-glass-panel border border-slate-200 dark:border-[#394553] rounded-2xl p-6 sm:p-7 shadow-xl space-y-5"
          >
            <div className="flex items-start justify-between gap-3">
              <div>
                <span className="text-[10px] font-semibold uppercase tracking-widest text-slate-500 dark:text-[#A8B5C4]">
                  Option A · Student Account
                </span>
                <h2 className="font-display text-xl sm:text-2xl font-bold text-slate-950 dark:text-[#F0F3F6] mt-0.5">
                  {mode === 'signin'
                    ? 'Student Sign In'
                    : mode === 'signup'
                      ? 'Create Student Account'
                      : 'Password Recovery'}
                </h2>
              </div>

              {mode === 'signup' && (
                <label className="flex items-start gap-2 text-xs text-slate-700 dark:text-[#A3ADBA] cursor-pointer select-none">
                  <input
                    type="checkbox"
                    checked={acceptedTerms}
                    onChange={(e) => setAcceptedTerms(e.target.checked)}
                    data-testid="signup-terms-checkbox"
                    className="mt-0.5 rounded border-slate-300 accent-[#35BFA0]"
                  />
                  <span>
                    I agree to the ConceptBridge AI Student Terms &amp; Privacy Policy (15-day free trial for eligible new accounts).
                  </span>
                </label>
              )}

              {mode !== 'forgot' && (
                <div
                  className="inline-flex p-0.5 rounded-lg bg-slate-100 dark:bg-[#171B21] border border-slate-200 dark:border-[#394553]"
                  role="tablist"
                >
                  <button
                    type="button"
                    role="tab"
                    aria-selected={mode === 'signin'}
                    data-testid="tab-signin"
                    onClick={() => switchMode('signin')}
                    className={`px-3 py-1.5 text-xs font-semibold rounded-md transition-colors ${
                      mode === 'signin'
                        ? 'bg-slate-900 text-white dark:bg-[#536273] dark:text-[#F0F3F6]'
                        : 'text-slate-600 dark:text-[#A3ADBA]'
                    }`}
                  >
                    Sign In
                  </button>
                  <button
                    type="button"
                    role="tab"
                    aria-selected={mode === 'signup'}
                    data-testid="login-mode-toggle"
                    onClick={() => switchMode('signup')}
                    className={`px-3 py-1.5 text-xs font-semibold rounded-md transition-colors ${
                      mode === 'signup'
                        ? 'bg-slate-900 text-white dark:bg-[#536273] dark:text-[#F0F3F6]'
                        : 'text-slate-600 dark:text-[#A3ADBA]'
                    }`}
                  >
                    Register
                  </button>
                </div>
              )}
            </div>

            {formError && (
              <div
                role="alert"
                data-testid="login-error-banner"
                className="flex items-start gap-2 px-3.5 py-2.5 text-xs font-medium text-rose-800 dark:text-rose-200 bg-rose-50 dark:bg-rose-950/60 border border-rose-200 dark:border-rose-500/40 rounded-xl"
              >
                <AlertCircle className="w-4 h-4 shrink-0 mt-0.5" aria-hidden="true" />
                <span>{formError}</span>
              </div>
            )}

            {recoveryNotice && (
              <div
                role="status"
                data-testid="forgot-password-status"
                className="flex items-start gap-2 px-3.5 py-3 text-xs text-amber-900 dark:text-amber-200 bg-amber-50 dark:bg-amber-950/40 border border-amber-200 dark:border-amber-500/40 rounded-xl leading-relaxed"
              >
                <HelpCircle className="w-4 h-4 shrink-0 mt-0.5" aria-hidden="true" />
                <span>{recoveryNotice}</span>
              </div>
            )}

            <form onSubmit={handleSubmit} className="space-y-4" noValidate>
              {mode === 'signup' && (
                <div>
                  <label
                    htmlFor="login-fullname"
                    className="block text-xs font-semibold text-slate-700 dark:text-[#F0F3F6] mb-1.5"
                  >
                    Student Full Name
                  </label>
                  <div className="relative">
                    <User
                      className="w-4 h-4 text-slate-400 dark:text-[#A3ADBA] absolute left-3.5 top-1/2 -translate-y-1/2"
                      aria-hidden="true"
                    />
                    <input
                      id="login-fullname"
                      type="text"
                      required
                      autoComplete="name"
                      value={fullName}
                      onChange={(e) => setFullName(e.target.value)}
                      placeholder="e.g., Priya Nair"
                      className="w-full pl-10 pr-3.5 py-2.5 text-sm rounded-xl bg-white dark:bg-[#171B21] border border-slate-300 dark:border-[#394553] text-slate-900 dark:text-[#F0F3F6] focus:outline-none focus:ring-2 focus:ring-[#536273]"
                    />
                  </div>
                </div>
              )}

              <div>
                <label
                  htmlFor="login-email"
                  className="block text-xs font-semibold text-slate-700 dark:text-[#F0F3F6] mb-1.5"
                >
                  Email Address
                </label>
                <div className="relative">
                  <Mail
                    className="w-4 h-4 text-slate-400 dark:text-[#A3ADBA] absolute left-3.5 top-1/2 -translate-y-1/2"
                    aria-hidden="true"
                  />
                  <input
                    id="login-email"
                    type="email"
                    required
                    autoComplete="email"
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    placeholder="student@university.edu"
                    className="w-full pl-10 pr-3.5 py-2.5 text-sm rounded-xl bg-white dark:bg-[#171B21] border border-slate-300 dark:border-[#394553] text-slate-900 dark:text-[#F0F3F6] focus:outline-none focus:ring-2 focus:ring-[#536273]"
                  />
                </div>
              </div>

              {mode === 'signup' && (
                <label className="flex items-start gap-2 text-xs text-slate-700 dark:text-[#A3ADBA] cursor-pointer select-none">
                  <input
                    type="checkbox"
                    checked={acceptedTerms}
                    onChange={(e) => setAcceptedTerms(e.target.checked)}
                    data-testid="signup-terms-checkbox"
                    className="mt-0.5 rounded border-slate-300 accent-[#35BFA0]"
                  />
                  <span>
                    I agree to the ConceptBridge AI Student Terms &amp; Privacy Policy (15-day free trial for eligible new accounts).
                  </span>
                </label>
              )}

              {mode !== 'forgot' && (
                <div>
                  <div className="flex items-center justify-between mb-1.5">
                    <label
                      htmlFor="login-password"
                      className="block text-xs font-semibold text-slate-700 dark:text-[#F0F3F6]"
                    >
                      Password
                    </label>
                    {mode === 'signup' && (
                      <span className="text-[11px] text-slate-500 dark:text-[#A3ADBA]">
                        Min. 8 characters
                      </span>
                    )}
                  </div>
                  <div className="relative">
                    <Lock
                      className="w-4 h-4 text-slate-400 dark:text-[#A3ADBA] absolute left-3.5 top-1/2 -translate-y-1/2"
                      aria-hidden="true"
                    />
                    <input
                      id="login-password"
                      type={showPassword ? 'text' : 'password'}
                      required
                      minLength={mode === 'signup' ? 8 : 1}
                      autoComplete={mode === 'signup' ? 'new-password' : 'current-password'}
                      value={password}
                      onChange={(e) => setPassword(e.target.value)}
                      placeholder={
                        mode === 'signup' ? 'Create a strong password (8+ chars)' : 'Enter password'
                      }
                      className="w-full pl-10 pr-10 py-2.5 text-sm rounded-xl bg-white dark:bg-[#171B21] border border-slate-300 dark:border-[#394553] text-slate-900 dark:text-[#F0F3F6] focus:outline-none focus:ring-2 focus:ring-[#536273]"
                    />
                    <button
                      type="button"
                      onClick={() => setShowPassword((prev) => !prev)}
                      aria-label={showPassword ? 'Hide password' : 'Show password'}
                      className="absolute right-3 top-1/2 -translate-y-1/2 p-1 text-slate-400 hover:text-slate-700 dark:hover:text-[#F0F3F6]"
                    >
                      {showPassword ? (
                        <EyeOff className="w-4 h-4" aria-hidden="true" />
                      ) : (
                        <Eye className="w-4 h-4" aria-hidden="true" />
                      )}
                    </button>
                  </div>
                </div>
              )}

              {mode === 'signup' && (
                <div>
                  <label
                    htmlFor="login-confirm-password"
                    className="block text-xs font-semibold text-slate-700 dark:text-[#F0F3F6] mb-1.5"
                  >
                    Confirm Password
                  </label>
                  <div className="relative">
                    <KeyRound
                      className="w-4 h-4 text-slate-400 dark:text-[#A3ADBA] absolute left-3.5 top-1/2 -translate-y-1/2"
                      aria-hidden="true"
                    />
                    <input
                      id="login-confirm-password"
                      type={showConfirmPassword ? 'text' : 'password'}
                      required
                      minLength={8}
                      autoComplete="new-password"
                      value={confirmPassword}
                      onChange={(e) => setConfirmPassword(e.target.value)}
                      placeholder="Re-enter password"
                      className="w-full pl-10 pr-10 py-2.5 text-sm rounded-xl bg-white dark:bg-[#171B21] border border-slate-300 dark:border-[#394553] text-slate-900 dark:text-[#F0F3F6] focus:outline-none focus:ring-2 focus:ring-[#536273]"
                    />
                    <button
                      type="button"
                      onClick={() => setShowConfirmPassword((prev) => !prev)}
                      aria-label={
                        showConfirmPassword ? 'Hide confirmation password' : 'Show confirmation password'
                      }
                      className="absolute right-3 top-1/2 -translate-y-1/2 p-1 text-slate-400 hover:text-slate-700 dark:hover:text-[#F0F3F6]"
                    >
                      {showConfirmPassword ? (
                        <EyeOff className="w-4 h-4" aria-hidden="true" />
                      ) : (
                        <Eye className="w-4 h-4" aria-hidden="true" />
                      )}
                    </button>
                  </div>
                  {confirmPassword && password === confirmPassword && (
                    <p className="inline-flex items-center gap-1 text-[11px] text-emerald-600 dark:text-emerald-400 mt-1">
                      <CheckCircle2 className="w-3 h-3" aria-hidden="true" />
                      <span>Passwords match</span>
                    </p>
                  )}
                </div>
              )}

              {mode === 'signup' && (
                <label className="flex items-start gap-2 text-xs text-slate-700 dark:text-[#A3ADBA] cursor-pointer select-none">
                  <input
                    type="checkbox"
                    checked={acceptedTerms}
                    onChange={(e) => setAcceptedTerms(e.target.checked)}
                    data-testid="signup-terms-checkbox"
                    className="mt-0.5 rounded border-slate-300 accent-[#35BFA0]"
                  />
                  <span>
                    I agree to the ConceptBridge AI Student Terms &amp; Privacy Policy (15-day free trial for eligible new accounts).
                  </span>
                </label>
              )}

              {mode !== 'forgot' && (
                <div className="flex items-center justify-between text-xs">
                  <label className="inline-flex items-center gap-2 text-slate-700 dark:text-[#A3ADBA] cursor-pointer select-none">
                    <input
                      type="checkbox"
                      checked={rememberMe}
                      onChange={(e) => setRememberMe(e.target.checked)}
                      className="rounded border-slate-300 accent-[#536273]"
                    />
                    <span>Keep me signed in</span>
                  </label>

                  {mode === 'signin' && (
                    <button
                      type="button"
                      data-testid="forgot-password-link"
                      onClick={() => switchMode('forgot')}
                      className="font-medium text-slate-700 dark:text-[#A8B5C4] hover:text-slate-950 dark:hover:text-[#F0F3F6] hover:underline"
                    >
                      Forgot password?
                    </button>
                  )}
                </div>
              )}

              <button
                type="submit"
                disabled={busy}
                data-testid="login-submit-button"
                className="w-full inline-flex items-center justify-center gap-2 py-2.5 px-4 text-sm font-semibold text-white dark:text-[#171B21] rounded-xl bg-slate-900 hover:bg-slate-800 dark:bg-[#A8B5C4] dark:hover:bg-[#F0F3F6] shadow-md transition-all cursor-pointer disabled:opacity-60"
              >
                {isSubmitting && <Loader2 className="w-4 h-4 animate-spin" aria-hidden="true" />}
                <span>
                  {mode === 'signin'
                    ? isSubmitting
                      ? 'Signing In...'
                      : 'Sign In to Workspace'
                    : mode === 'signup'
                      ? isSubmitting
                        ? 'Creating Account...'
                        : 'Create Student Account'
                      : isSubmitting
                        ? 'Checking Recovery Config...'
                        : 'Check Recovery Availability'}
                </span>
              </button>

              {mode === 'forgot' && (
                <button
                  type="button"
                  onClick={() => switchMode('signin')}
                  className="w-full py-2 text-xs font-medium text-slate-600 dark:text-[#A8B5C4] hover:underline"
                >
                  Back to Sign In
                </button>
              )}
            </form>
          </motion.div>

          {/* Option B: Clearly Separated Interactive Demo Environment */}
          <div
            data-testid="demo-access-card"
            className="cb-steel-card rounded-2xl p-5 border border-slate-200 dark:border-[#394553] space-y-3"
          >
            <div className="flex items-start justify-between gap-3">
              <div>
                <span className="text-[10px] font-semibold uppercase tracking-widest text-amber-700 dark:text-amber-300">
                  Option B · Explore Demo
                </span>
                <h3 className="font-display text-base font-bold text-slate-900 dark:text-[#F0F3F6] mt-0.5">
                  Try ConceptBridge AI Sandbox
                </h3>
              </div>
              <span className="px-2 py-0.5 rounded-md text-[10px] font-mono bg-amber-500/15 text-amber-700 dark:text-amber-200 border border-amber-500/30">
                Sample Data
              </span>
            </div>
            <p className="text-xs text-slate-600 dark:text-[#A3ADBA] leading-relaxed">
              Launch an isolated sample student profile with preloaded subjects, 3D knowledge graphs, quizzes, and revision timelines. Real student accounts remain completely separate.
            </p>
            <button
              type="button"
              disabled={busy}
              onClick={handleDemoSignIn}
              data-testid="login-demo-button"
              className="w-full inline-flex items-center justify-center gap-2 py-2.5 px-4 text-xs font-semibold rounded-xl border border-slate-300 dark:border-[#536273] text-slate-800 dark:text-[#F0F3F6] bg-white dark:bg-[#20262E] hover:bg-slate-50 dark:hover:bg-[#313B47] transition-colors cursor-pointer disabled:opacity-60"
            >
              {isStartingDemo ? (
                <>
                  <Loader2 className="w-3.5 h-3.5 animate-spin" aria-hidden="true" />
                  <span>Starting Demo Workspace...</span>
                </>
              ) : (
                <>
                  <Compass className="w-3.5 h-3.5" aria-hidden="true" />
                  <span>Explore Demo Environment</span>
                </>
              )}
            </button>
          </div>

          {/* 15-Day Free Trial & Pricing Link */}
          <div className="flex flex-wrap items-center justify-between gap-2 px-4 py-3 rounded-xl bg-[#35BFA0]/10 border border-[#35BFA0]/35 text-xs">
            <div className="text-slate-800 dark:text-[#F0F3F6]">
              <strong className="text-[#19997C] dark:text-[#35BFA0]">15-Day Free Trial</strong>{' '}
              included on eligible new student accounts.
            </div>
            <button
              type="button"
              data-testid="login-view-pricing-button"
              onClick={() => setShowPricingModal(true)}
              className="inline-flex items-center gap-1.5 font-semibold text-[#19997C] dark:text-[#35BFA0] hover:underline shrink-0"
            >
              <CreditCard className="w-3.5 h-3.5" aria-hidden="true" />
              <span>View Pricing &amp; Plans</span>
            </button>
          </div>
        </div>
      </section>

      {/* Public Pricing & Plans Modal */}
      {showPricingModal && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label="ConceptBridge AI Pricing and 15-Day Free Trial"
          className="fixed inset-0 z-50 flex items-center justify-center bg-[#0d1014]/85 p-4 backdrop-blur-md overflow-y-auto"
        >
          <div className="cb-steel-card w-full max-w-5xl max-h-[90vh] overflow-y-auto rounded-2xl p-6 sm:p-8 border border-[#394553] space-y-5 my-auto">
            <div className="flex items-start justify-between gap-4 border-b border-slate-200 dark:border-[#394553] pb-4">
              <div>
                <h2 className="font-display text-xl sm:text-2xl font-bold text-slate-900 dark:text-[#F0F3F6]">
                  ConceptBridge AI Plans &amp; 15-Day Free Trial
                </h2>
                <p className="text-xs sm:text-sm text-slate-600 dark:text-[#A3ADBA] mt-1">
                  Live backend-configured plans. Start with a 15-day free trial or explore the isolated demo sandbox first.
                </p>
              </div>
              <button
                type="button"
                onClick={() => setShowPricingModal(false)}
                aria-label="Close pricing"
                className="p-2 rounded-lg text-slate-500 hover:text-slate-900 dark:text-[#A3ADBA] dark:hover:text-[#F0F3F6] hover:bg-slate-100 dark:hover:bg-[#252D37]"
              >
                <X className="w-5 h-5" />
              </button>
            </div>

            <PricingView
              isAuthenticated={false}
              onRequestRegister={() => {
                setShowPricingModal(false);
                switchMode('signup');
              }}
            />
          </div>
        </div>
      )}
    </div>
  );
}

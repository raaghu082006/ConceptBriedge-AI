import {
  ChevronLeft,
  ChevronRight,
  LogOut,
  Menu,
  Moon,
  Plus,
  SlidersHorizontal,
  Sun,
  X,
} from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import type { SupportedLanguage } from '../types/learning';
import type { AuthSession, ThemeMode } from '../utils/uiPreferences';
import { LANGUAGE_OPTIONS } from '../utils/voiceEngine';
import { BrandMark } from './BrandMark';

export type AppSection =
  | 'dashboard'
  | 'subjects'
  | 'graph'
  | 'study'
  | 'practice'
  | 'planner'
  | 'analytics'
  | 'tutor'
  | 'upload'
  | 'pricing'
  | 'settings';

interface TopBarProps {
  activeSection: AppSection;
  theme: ThemeMode;
  reducedMotion: boolean;
  language: SupportedLanguage;
  session: AuthSession | null;
  sidebarCollapsed: boolean;
  mobileNavOpen: boolean;
  onToggleSidebar: () => void;
  onToggleMobileNav: () => void;
  onNavigate: (section: AppSection) => void;
  onOpenAddSubject: () => void;
  onToggleTheme: () => void;
  onToggleReducedMotion: () => void;
  onSignOut: () => void;
}

const SECTION_TITLES: Record<AppSection, string> = {
  dashboard: 'Learning Command Center',
  subjects: 'My Subjects',
  graph: '3D Knowledge Graph',
  study: 'Study Workspace',
  practice: 'Practice Zone',
  planner: 'Revision Planner',
  analytics: 'Learning Analytics',
  tutor: 'AI Voice Tutor',
  upload: 'Upload Materials',
  pricing: 'Subscription & Plans',
  settings: 'Preferences & Language',
};

export function TopBar({
  activeSection,
  theme,
  reducedMotion,
  language,
  session,
  sidebarCollapsed,
  mobileNavOpen,
  onToggleSidebar,
  onToggleMobileNav,
  onNavigate,
  onOpenAddSubject,
  onToggleTheme,
  onToggleReducedMotion,
  onSignOut,
}: TopBarProps) {
  const [prefsOpen, setPrefsOpen] = useState(false);
  const prefsRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    function handleOutsideClick(e: MouseEvent) {
      if (prefsRef.current && !prefsRef.current.contains(e.target as Node)) {
        setPrefsOpen(false);
      }
    }
    if (prefsOpen) {
      document.addEventListener('mousedown', handleOutsideClick);
      return () => document.removeEventListener('mousedown', handleOutsideClick);
    }
  }, [prefsOpen]);

  const langMeta = LANGUAGE_OPTIONS[language];

  return (
    <header className="sticky top-0 z-30 cb-glass-panel border-b border-slate-200 dark:border-[#394553]">
      <div className="px-3 sm:px-6 h-16 flex items-center justify-between gap-3">
        {/* Left: Mobile Drawer Toggle + Desktop Collapse + Brand/Title */}
        <div className="flex items-center gap-2.5 sm:gap-3 min-w-0">
          <button
            type="button"
            onClick={onToggleMobileNav}
            aria-label={mobileNavOpen ? 'Close navigation menu' : 'Open navigation menu'}
            aria-expanded={mobileNavOpen}
            className="lg:hidden p-2 rounded-lg border border-slate-300 dark:border-[#394553] bg-white dark:bg-[#20262E] text-slate-700 dark:text-[#F0F3F6] hover:border-slate-400 dark:hover:border-[#536273]"
          >
            {mobileNavOpen ? <X className="w-4 h-4" /> : <Menu className="w-4 h-4" />}
          </button>

          <button
            type="button"
            onClick={onToggleSidebar}
            aria-label={sidebarCollapsed ? 'Expand sidebar' : 'Collapse sidebar'}
            className="hidden lg:inline-flex p-1.5 rounded-lg border border-slate-300 dark:border-[#394553] bg-white dark:bg-[#20262E] text-slate-600 dark:text-[#A8B5C4] hover:text-slate-900 dark:hover:text-[#F0F3F6] transition-colors"
          >
            {sidebarCollapsed ? (
              <ChevronRight className="w-4 h-4" />
            ) : (
              <ChevronLeft className="w-4 h-4" />
            )}
          </button>

          <button
            type="button"
            onClick={() => onNavigate('dashboard')}
            className="lg:hidden whitespace-nowrap shrink-0 rounded-lg focus-visible:outline-2"
          >
            <BrandMark size={28} compact />
          </button>

          <div className="hidden sm:flex flex-col min-w-0">
            <span className="text-[11px] font-medium uppercase tracking-wider text-slate-500 dark:text-[#A3ADBA]">
              ConceptBridge AI
            </span>
            <h2 className="font-display text-sm sm:text-base font-semibold text-slate-900 dark:text-[#F0F3F6] truncate">
              {SECTION_TITLES[activeSection]}
            </h2>
          </div>
        </div>

        {/* Right: Demo Exit pill + Language pill + Add Subject + Prefs */}
        <div className="flex items-center gap-2 shrink-0">
          {session?.isDemo && (
            <button
              type="button"
              onClick={onSignOut}
              data-testid="topbar-exit-demo"
              className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg border border-amber-500/40 bg-amber-500/10 hover:bg-amber-500/20 text-xs font-semibold text-amber-800 dark:text-amber-200 transition-colors"
            >
              <LogOut className="w-3.5 h-3.5" aria-hidden="true" />
              <span>Exit Demo</span>
            </button>
          )}

          <button
            type="button"
            onClick={() => onNavigate('settings')}
            data-testid="topbar-language-pill"
            title="Change learning & voice language"
            className="hidden sm:inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg border border-slate-300 dark:border-[#394553] bg-slate-50 dark:bg-[#20262E] text-xs font-medium text-slate-700 dark:text-[#A8B5C4] hover:border-slate-400 dark:hover:border-[#536273] transition-colors"
          >
            <span className="font-mono text-[10px] px-1.5 py-0.5 rounded bg-slate-200 dark:bg-[#252D37] text-slate-800 dark:text-[#F0F3F6]">
              {langMeta.shortTag}
            </span>
            <span>{langMeta.label}</span>
          </button>

          <button
            type="button"
            onClick={onOpenAddSubject}
            data-testid="topbar-add-subject"
            className="inline-flex items-center gap-1.5 px-3 sm:px-4 py-2 text-xs sm:text-sm font-semibold rounded-lg bg-slate-900 hover:bg-slate-800 dark:bg-[#536273] dark:hover:bg-[#627386] text-white border border-slate-700 dark:border-[#A8B5C4]/30 transition-colors whitespace-nowrap"
          >
            <Plus className="w-3.5 h-3.5 sm:w-4 sm:h-4" aria-hidden="true" />
            <span className="sm:hidden">Subject</span>
            <span className="hidden sm:inline">Add Subject</span>
          </button>

          <div ref={prefsRef} className="relative">
            <button
              type="button"
              onClick={() => setPrefsOpen((o) => !o)}
              aria-expanded={prefsOpen}
              aria-label="Workspace theme, motion, and account settings"
              data-testid="topbar-preferences-button"
              className="p-2 rounded-lg border border-slate-300 dark:border-[#394553] bg-white dark:bg-[#20262E] text-slate-700 dark:text-[#A8B5C4] hover:text-slate-950 dark:hover:text-[#F0F3F6] hover:border-slate-400 dark:hover:border-[#536273] transition-colors"
            >
              <SlidersHorizontal className="w-4 h-4" aria-hidden="true" />
            </button>

            {prefsOpen && (
              <div
                data-testid="preferences-popover"
                className="absolute right-0 mt-2 w-64 rounded-xl border border-slate-200 dark:border-[#394553] bg-white dark:bg-[#20262E] shadow-xl p-3.5 space-y-3 z-50"
              >
                {session && (
                  <div className="pb-2.5 border-b border-slate-200 dark:border-[#394553]">
                    <div className="text-xs font-semibold text-slate-900 dark:text-[#F0F3F6] truncate">
                      {session.name}
                    </div>
                    <div className="text-[11px] text-slate-500 dark:text-[#A3ADBA] truncate">
                      {session.email}
                    </div>
                  </div>
                )}

                <div className="space-y-1.5">
                  <button
                    type="button"
                    onClick={onToggleTheme}
                    data-testid="theme-toggle-button"
                    className="w-full flex items-center justify-between px-2.5 py-2 text-xs font-medium rounded-lg text-slate-700 dark:text-[#F0F3F6] hover:bg-slate-100 dark:hover:bg-[#252D37] transition-colors"
                  >
                    <span className="inline-flex items-center gap-2">
                      {theme === 'dark' ? (
                        <Sun className="w-3.5 h-3.5 text-amber-400" aria-hidden="true" />
                      ) : (
                        <Moon className="w-3.5 h-3.5 text-slate-600" aria-hidden="true" />
                      )}
                      <span>Theme</span>
                    </span>
                    <span className="font-mono text-[11px] text-slate-600 dark:text-[#A8B5C4] capitalize">
                      {theme === 'dark' ? 'Charcoal' : 'Light'}
                    </span>
                  </button>

                  <button
                    type="button"
                    onClick={onToggleReducedMotion}
                    data-testid="reduced-motion-toggle"
                    aria-pressed={reducedMotion}
                    className="w-full flex items-center justify-between px-2.5 py-2 text-xs font-medium rounded-lg text-slate-700 dark:text-[#F0F3F6] hover:bg-slate-100 dark:hover:bg-[#252D37] transition-colors"
                  >
                    <span>Reduced Motion</span>
                    <span className="font-mono text-[11px] text-slate-600 dark:text-[#A8B5C4]">
                      {reducedMotion ? 'On' : 'Off'}
                    </span>
                  </button>

                  <button
                    type="button"
                    onClick={() => {
                      setPrefsOpen(false);
                      onNavigate('settings');
                    }}
                    className="w-full text-left px-2.5 py-2 text-xs font-medium rounded-lg text-slate-700 dark:text-[#F0F3F6] hover:bg-slate-100 dark:hover:bg-[#252D37] transition-colors"
                  >
                    Language &amp; Voice Settings ({langMeta.label})
                  </button>

                  <button
                    type="button"
                    onClick={() => {
                      setPrefsOpen(false);
                      onSignOut();
                    }}
                    data-testid="sign-out-button"
                    className="w-full flex items-center gap-2 px-2.5 py-2 text-xs font-medium rounded-lg text-rose-600 dark:text-rose-400 hover:bg-rose-50 dark:hover:bg-rose-950/40 transition-colors"
                  >
                    <LogOut className="w-3.5 h-3.5" aria-hidden="true" />
                    <span>{session?.isDemo ? 'Exit Demo' : 'Sign Out'}</span>
                  </button>
                </div>
              </div>
            )}
          </div>
        </div>
      </div>
    </header>
  );
}

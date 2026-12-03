import type { ConceptNode, SupportedLanguage } from '../types/learning';

export type ThemeMode = 'light' | 'dark';

export interface AuthSession {
  id?: string;
  name: string;
  email: string;
  isDemo?: boolean;
  preferredLanguage?: SupportedLanguage | null;
  languageOnboarded?: boolean;
  rememberMe: boolean;
  signedInAt: string;
}

export type SubjectMotif =
  | 'math'
  | 'physics'
  | 'biology'
  | 'chemistry'
  | 'computing'
  | 'commerce'
  | 'humanities'
  | 'general';

export interface SubjectVisualTheme {
  motif: SubjectMotif;
  accentHex: string;
  secondaryHex: string;
  gradientClass: string;
  label: string;
}

export interface KnowledgeNodePalette {
  hex: string;
  emissiveHex: string;
  ringHex: string;
  label: string;
  badgeTextClass: string;
  badgeBgClass: string;
  borderClass: string;
}

const THEME_STORAGE_KEY = 'conceptbridge_theme_v1';
const REDUCED_MOTION_STORAGE_KEY = 'conceptbridge_reduced_motion_v1';

export function loadStoredTheme(): ThemeMode {
  if (typeof window === 'undefined') return 'dark';
  try {
    const raw = window.localStorage.getItem(THEME_STORAGE_KEY);
    if (raw === 'light' || raw === 'dark') return raw;
  } catch {
    // ignore storage failures
  }
  return 'dark';
}

export function saveStoredTheme(theme: ThemeMode): void {
  if (typeof window === 'undefined') return;
  try {
    window.localStorage.setItem(THEME_STORAGE_KEY, theme);
  } catch {
    // ignore storage failures
  }
}

export function loadStoredReducedMotion(): boolean {
  if (typeof window === 'undefined') return false;
  try {
    const raw = window.localStorage.getItem(REDUCED_MOTION_STORAGE_KEY);
    if (raw === 'true') return true;
    if (raw === 'false') return false;
    if (window.matchMedia?.('(prefers-reduced-motion: reduce)').matches) {
      return true;
    }
  } catch {
    // ignore
  }
  return false;
}

export function saveStoredReducedMotion(reduced: boolean): void {
  if (typeof window === 'undefined') return;
  try {
    window.localStorage.setItem(REDUCED_MOTION_STORAGE_KEY, String(reduced));
  } catch {
    // ignore
  }
}

export function deriveDisplayNameFromEmail(email: string): string {
  const local = email.split('@')[0]?.trim() || '';
  if (!local) return 'Learner';
  const cleaned = local
    .replace(/[._-]+/g, ' ')
    .replace(/\d+/g, ' ')
    .trim();
  if (!cleaned) return 'Learner';
  return cleaned
    .split(/\s+/)
    .slice(0, 2)
    .map((part) => part.charAt(0).toUpperCase() + part.slice(1).toLowerCase())
    .join(' ');
}

export function getTimeOfDayGreeting(studentName: string, date: Date = new Date()): string {
  const safeName = studentName.trim() || 'Learner';
  const hour = date.getHours();
  if (hour >= 5 && hour < 12) return `Good morning, ${safeName}`;
  if (hour >= 12 && hour < 17) return `Good afternoon, ${safeName}`;
  return `Good evening, ${safeName}`;
}

export function getSubjectVisualTheme(subjectName: string, category: string): SubjectVisualTheme {
  const combined = `${subjectName} ${category}`.toLowerCase();

  if (/(math|calculus|algebra|geometry|statistics|trigonometry)/.test(combined)) {
    return {
      motif: 'math',
      accentHex: '#A8B5C4',
      secondaryHex: '#536273',
      gradientClass: 'from-slate-500/12 via-slate-400/8 to-transparent',
      label: 'Quantitative & Proofs',
    };
  }
  if (/(physics|mechanics|quantum|astronomy|optics|electrical|electronics)/.test(combined)) {
    return {
      motif: 'physics',
      accentHex: '#94A3B8',
      secondaryHex: '#536273',
      gradientClass: 'from-slate-400/12 via-slate-500/8 to-transparent',
      label: 'Physical Systems',
    };
  }
  if (/(biology|zoology|botany|biotech|anatomy|genetics|medicine|life)/.test(combined)) {
    return {
      motif: 'biology',
      accentHex: '#10B981',
      secondaryHex: '#536273',
      gradientClass: 'from-emerald-500/10 via-slate-500/8 to-transparent',
      label: 'Life Sciences',
    };
  }
  if (/(chem|organic|molecular|biochem)/.test(combined)) {
    return {
      motif: 'chemistry',
      accentHex: '#A8B5C4',
      secondaryHex: '#536273',
      gradientClass: 'from-slate-500/12 via-slate-600/8 to-transparent',
      label: 'Molecular Sciences',
    };
  }
  if (
    /(computer|data structures|database|dbms|operating|network|software|ai|machine learning|python|java|cyber|cloud|engineering)/.test(
      combined
    )
  ) {
    return {
      motif: 'computing',
      accentHex: '#A8B5C4',
      secondaryHex: '#536273',
      gradientClass: 'from-slate-500/12 via-slate-400/8 to-transparent',
      label: 'Systems & Computing',
    };
  }
  if (/(econom|account|finance|business|marketing|tax|commerce)/.test(combined)) {
    return {
      motif: 'commerce',
      accentHex: '#F59E0B',
      secondaryHex: '#536273',
      gradientClass: 'from-amber-500/10 via-slate-500/8 to-transparent',
      label: 'Economics & Strategy',
    };
  }
  if (/(history|geography|politic|sociology|psych|philos|literature|english|humanities|law)/.test(combined)) {
    return {
      motif: 'humanities',
      accentHex: '#A8B5C4',
      secondaryHex: '#536273',
      gradientClass: 'from-slate-400/12 via-amber-500/8 to-transparent',
      label: 'Humanities & Discourse',
    };
  }

  return {
    motif: 'general',
    accentHex: '#A8B5C4',
    secondaryHex: '#536273',
    gradientClass: 'from-slate-500/12 via-slate-400/8 to-transparent',
    label: category || 'Multi-Disciplinary',
  };
}

export function getKnowledgeNodePalette(
  status: ConceptNode['status'],
  hasPrereqGap: boolean,
  mastery: number
): KnowledgeNodePalette {
  if (hasPrereqGap) {
    return {
      hex: '#EF4444',
      emissiveHex: '#991B1B',
      ringHex: '#FCA5A5',
      label: 'Revision / Gap Blocker',
      badgeTextClass: 'text-rose-700 dark:text-rose-300',
      badgeBgClass: 'bg-rose-50 dark:bg-rose-950/60',
      borderClass: 'border-rose-300 dark:border-rose-500/50',
    };
  }
  if (status === 'needs_revision' || (status === 'mastered' && mastery < 75)) {
    return {
      hex: '#F59E0B',
      emissiveHex: '#92400E',
      ringHex: '#FCD34D',
      label: 'Needs Improvement',
      badgeTextClass: 'text-amber-700 dark:text-amber-300',
      badgeBgClass: 'bg-amber-50 dark:bg-amber-950/60',
      borderClass: 'border-amber-300 dark:border-amber-500/50',
    };
  }
  if (status === 'mastered') {
    return {
      hex: '#10B981',
      emissiveHex: '#065F46',
      ringHex: '#6EE7B7',
      label: 'Mastered',
      badgeTextClass: 'text-emerald-700 dark:text-emerald-300',
      badgeBgClass: 'bg-emerald-50 dark:bg-emerald-950/60',
      borderClass: 'border-emerald-300 dark:border-emerald-500/50',
    };
  }
  if (status === 'in_progress') {
    return {
      hex: '#38BDF8',
      emissiveHex: '#1E40AF',
      ringHex: '#7DD3FC',
      label: 'In Progress',
      badgeTextClass: 'text-sky-700 dark:text-sky-300',
      badgeBgClass: 'bg-sky-50 dark:bg-sky-950/60',
      borderClass: 'border-sky-300 dark:border-sky-500/50',
    };
  }
  return {
    hex: '#94A3B8',
    emissiveHex: '#334155',
    ringHex: '#CBD5E1',
    label: 'Not Started',
    badgeTextClass: 'text-slate-600 dark:text-slate-300',
    badgeBgClass: 'bg-slate-100 dark:bg-slate-800/70',
    borderClass: 'border-slate-300 dark:border-slate-600',
  };
}

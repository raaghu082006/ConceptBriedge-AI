/**
 * @license
 * SPDX-License-Identifier: Apache-2.0
 */

import { motion } from 'motion/react';
import { useCallback, useEffect, useState } from 'react';
import { AddSubjectModal } from './components/AddSubjectModal';
import { AnalyticsView } from './components/AnalyticsView';
import { AppLoadingScreen } from './components/AppLoadingScreen';
import { ConfirmDialog, ToastContainer, type ToastItem } from './components/ConfirmAndToast';
import { DashboardView } from './components/DashboardView';
import { FloatingVoiceAssistant } from './components/FloatingVoiceAssistant';
import { KnowledgeGraphView } from './components/KnowledgeGraphView';
import { LanguageOnboardingModal } from './components/LanguageOnboardingModal';
import { LoginView } from './components/LoginView';
import { MySubjectsView } from './components/MySubjectsView';
import { PracticeZoneView } from './components/PracticeZoneView';
import { PricingView } from './components/PricingView';
import { RevisionPlannerView } from './components/RevisionPlannerView';
import { SettingsView } from './components/SettingsView';
import { SidebarNav } from './components/SidebarNav';
import { StudyWorkspaceView } from './components/StudyWorkspaceView';
import { ThankYouScreen } from './components/ThankYouScreen';
import { TopBar, type AppSection } from './components/TopBar';
import { UploadMaterialView } from './components/UploadMaterialView';
import { VoiceTutorPanel } from './components/VoiceTutorPanel';
import { WelcomeScreen } from './components/WelcomeScreen';
import type {
  ConceptNode,
  DashboardMetrics,
  DifficultyLevel,
  Subject,
  SubscriptionStatus,
  SupportedLanguage,
} from './types/learning';
import {
  addConceptApi,
  applyAutoScheduleApi,
  createSubjectApi,
  deleteMaterialApi,
  deleteSubjectApi,
  fetchCurrentSession,
  fetchDashboardMetricsApi,
  fetchSubscriptionStatusApi,
  loginDemoAccount,
  logoutAccount,
  replaceMaterialApi,
  reprocessMaterialApi,
  rescheduleRevisionApi,
  updateConceptProgressApi,
  updateStudentLanguageApi,
  updateSubjectApi,
} from './utils/apiClient';
import {
  loadStoredReducedMotion,
  loadStoredTheme,
  saveStoredReducedMotion,
  saveStoredTheme,
  type AuthSession,
  type ThemeMode,
} from './utils/uiPreferences';
import { stopSpeaking } from './utils/voiceEngine';

const VALID_SECTIONS: AppSection[] = [
  'dashboard',
  'subjects',
  'graph',
  'study',
  'practice',
  'planner',
  'analytics',
  'tutor',
  'upload',
  'pricing',
  'settings',
];

function hasAutostartFlag(): boolean {
  if (typeof window === 'undefined') return false;
  try {
    return new URLSearchParams(window.location.search).get('autostart') === '1';
  } catch {
    return false;
  }
}

function readRouteFromHash(): {
  section: AppSection | null;
  reviewAssessmentId: string | null;
} {
  if (typeof window === 'undefined') {
    return { section: null, reviewAssessmentId: null };
  }
  const raw = window.location.hash.replace(/^#\/?/, '').trim();
  const reviewMatch = raw.match(/^practice\/review\/([^/?#]+)/);
  if (reviewMatch && reviewMatch[1]) {
    return {
      section: 'practice',
      reviewAssessmentId: decodeURIComponent(reviewMatch[1]),
    };
  }
  const sec = raw as AppSection;
  return {
    section: VALID_SECTIONS.includes(sec) ? sec : null,
    reviewAssessmentId: null,
  };
}

function setLocationHash(hashValue: string, replace = false) {
  if (typeof window === 'undefined') return;
  const target = `#${hashValue}`;
  if (window.location.hash !== target) {
    if (replace) {
      window.history.replaceState(null, '', target);
    } else {
      window.history.pushState(null, '', target);
    }
  }
}

export default function App() {
  const [theme, setTheme] = useState<ThemeMode>(() => loadStoredTheme());
  const [reducedMotion, setReducedMotion] = useState<boolean>(() => loadStoredReducedMotion());
  const [authSession, setAuthSession] = useState<AuthSession | null>(null);
  const [isHydratingSession, setIsHydratingSession] = useState<boolean>(true);
  const [isSplashVisible, setIsSplashVisible] = useState<boolean>(
    () => !hasAutostartFlag() && !loadStoredReducedMotion()
  );

  const [subjects, setSubjects] = useState<Subject[]>([]);
  const [subscription, setSubscription] = useState<SubscriptionStatus | null>(null);
  const [dashboardMetrics, setDashboardMetrics] = useState<DashboardMetrics | null>(null);
  const [welcomeState, setWelcomeState] = useState<{ isFirstTime: boolean } | null>(null);
  const [thankYouState, setThankYouState] = useState<{ wasDemo: boolean } | null>(null);
  const [signOutConfirmOpen, setSignOutConfirmOpen] = useState(false);
  const [activeSubjectId, setActiveSubjectId] = useState<string>('');
  const [activeSection, setActiveSection] = useState<AppSection>('dashboard');
  const [reviewAssessmentId, setReviewAssessmentId] = useState<string | null>(null);
  const [studyConceptId, setStudyConceptId] = useState<string | undefined>(undefined);
  const [practiceConceptId, setPracticeConceptId] = useState<string | undefined>(undefined);
  const [practiceDocumentId, setPracticeDocumentId] = useState<string | undefined>(undefined);
  const [isAddModalOpen, setIsAddModalOpen] = useState(false);
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);
  const [mobileNavOpen, setMobileNavOpen] = useState(false);
  const [appError, setAppError] = useState('');
  const [toasts, setToasts] = useState<ToastItem[]>([]);

  const pushToast = useCallback((message: string, tone: ToastItem['tone'] = 'success') => {
    const id = `${Date.now()}-${Math.random()}`;
    setToasts((prev) => [...prev.slice(-3), { id, message, tone }]);
    window.setTimeout(() => {
      setToasts((prev) => prev.filter((t) => t.id !== id));
    }, 3800);
  }, []);

  const refreshMetrics = useCallback(async () => {
    try {
      const m = await fetchDashboardMetricsApi();
      setDashboardMetrics(m);
    } catch {
      // keep existing metrics silently
    }
  }, []);

  // Sync Tailwind dark mode class & reduced-motion class on <html>
  useEffect(() => {
    const root = document.documentElement;
    if (theme === 'dark') {
      root.classList.add('dark');
    } else {
      root.classList.remove('dark');
    }
    saveStoredTheme(theme);
  }, [theme]);

  useEffect(() => {
    const root = document.documentElement;
    if (reducedMotion) {
      root.classList.add('reduce-motion');
    } else {
      root.classList.remove('reduce-motion');
    }
    saveStoredReducedMotion(reducedMotion);
  }, [reducedMotion]);

  useEffect(() => {
    if (!isSplashVisible) return;
    const timer = window.setTimeout(() => setIsSplashVisible(false), 420);
    return () => window.clearTimeout(timer);
  }, [isSplashVisible]);

  // Hydrate authenticated session & per-user SQLite subjects + metrics on mount
  useEffect(() => {
    let cancelled = false;

    async function hydrate() {
      try {
        const existing = await fetchCurrentSession();
        if (cancelled) return;
        if (existing) {
          const onboarded = Boolean(existing.user.languageOnboarded && existing.user.preferredLanguage);
          setAuthSession({
            id: existing.user.id,
            name: existing.user.name,
            email: existing.user.email,
            isDemo: existing.user.isDemo,
            preferredLanguage: existing.user.preferredLanguage ?? null,
            languageOnboarded: onboarded,
            rememberMe: true,
            signedInAt: existing.user.createdAt,
          });
          setSubjects(existing.subjects);
          setSubscription(existing.subscription ?? null);
          setActiveSubjectId(existing.subjects[0]?.id ?? '');
          if (onboarded) {
            const hashRoute = readRouteFromHash();
            setActiveSection(hashRoute.section ?? 'dashboard');
            setReviewAssessmentId(hashRoute.reviewAssessmentId);
            await refreshMetrics();
          }
          setIsHydratingSession(false);
          return;
        }

        if (hasAutostartFlag()) {
          const demo = await loginDemoAccount();
          if (cancelled) return;
          setAuthSession({
            id: demo.user.id,
            name: demo.user.name,
            email: demo.user.email,
            isDemo: true,
            preferredLanguage: demo.user.preferredLanguage ?? 'english',
            languageOnboarded: true,
            rememberMe: false,
            signedInAt: new Date().toISOString(),
          });
          setSubjects(demo.subjects);
          setSubscription(demo.subscription ?? null);
          setActiveSubjectId(demo.subjects[0]?.id ?? '');
          const hashRoute = readRouteFromHash();
          setActiveSection(hashRoute.section ?? 'dashboard');
          setReviewAssessmentId(hashRoute.reviewAssessmentId);
          await refreshMetrics();
        }
      } catch {
        // leave unauthenticated
      } finally {
        if (!cancelled) setIsHydratingSession(false);
      }
    }

    hydrate();
    return () => {
      cancelled = true;
    };
  }, [refreshMetrics]);

  const activeLanguage: SupportedLanguage = authSession?.preferredLanguage ?? 'english';
  const needsLanguageOnboarding = Boolean(
    authSession && !authSession.languageOnboarded && !authSession.preferredLanguage
  );

  // Sync browser Back/Forward history and prevent unauthenticated/pre-onboarding protected routes
  useEffect(() => {
    if (typeof window === 'undefined' || isHydratingSession) return;

    if (!authSession) {
      if (window.location.hash !== '#login') {
        window.history.replaceState(null, '', '#login');
      }
    } else if (needsLanguageOnboarding) {
      if (window.location.hash !== '#onboarding') {
        window.history.replaceState(null, '', '#onboarding');
      }
    } else {
      const target =
        activeSection === 'practice' && reviewAssessmentId
          ? `#practice/review/${encodeURIComponent(reviewAssessmentId)}`
          : `#${activeSection}`;
      if (window.location.hash !== target) {
        window.history.pushState(null, '', target);
      }
    }

    function onHashOrPopState() {
      if (!authSession) {
        if (window.location.hash !== '#login') {
          window.history.replaceState(null, '', '#login');
        }
        return;
      }
      if (needsLanguageOnboarding) {
        if (window.location.hash !== '#onboarding') {
          window.history.replaceState(null, '', '#onboarding');
        }
        return;
      }
      const next = readRouteFromHash();
      if (next.section && next.section !== activeSection) {
        setActiveSection(next.section);
      }
      if (next.reviewAssessmentId !== reviewAssessmentId) {
        setReviewAssessmentId(next.reviewAssessmentId);
      }
    }

    window.addEventListener('hashchange', onHashOrPopState);
    window.addEventListener('popstate', onHashOrPopState);
    return () => {
      window.removeEventListener('hashchange', onHashOrPopState);
      window.removeEventListener('popstate', onHashOrPopState);
    };
  }, [authSession, needsLanguageOnboarding, activeSection, reviewAssessmentId, isHydratingSession]);

  function handleSignIn(
    session: AuthSession,
    loadedSubjects: Subject[],
    meta?: { isFirstTime?: boolean; subscription?: SubscriptionStatus | null }
  ) {
    setAppError('');
    setThankYouState(null);
    setAuthSession(session);
    setSubjects(loadedSubjects);
    setActiveSubjectId(loadedSubjects[0]?.id ?? '');
    setActiveSection('dashboard');
    if (meta?.subscription) {
      setSubscription(meta.subscription);
    } else {
      void fetchSubscriptionStatusApi().then(setSubscription).catch(() => {});
    }
    if (session.languageOnboarded || session.preferredLanguage) {
      setWelcomeState({ isFirstTime: Boolean(meta?.isFirstTime) });
      setLocationHash('dashboard', true);
      void refreshMetrics();
    } else {
      setWelcomeState(null);
      setLocationHash('onboarding', true);
    }
  }

  async function executeSignOut(showThankYouScreen = true) {
    const wasDemo = Boolean(authSession?.isDemo);
    stopSpeaking();
    setSignOutConfirmOpen(false);
    try {
      await logoutAccount();
    } catch {
      // Clear client workspace even if token already expired on server
    } finally {
      setAuthSession(null);
      setSubjects([]);
      setSubscription(null);
      setDashboardMetrics(null);
      setWelcomeState(null);
      setActiveSubjectId('');
      setActiveSection('dashboard');
      setStudyConceptId(undefined);
      setPracticeConceptId(undefined);
      setMobileNavOpen(false);
      setAppError('');
      setThankYouState(showThankYouScreen ? { wasDemo } : null);
      setLocationHash('login', true);
    }
  }

  async function handleConfirmLanguage(lang: SupportedLanguage) {
    const updatedUser = await updateStudentLanguageApi(lang);
    const wasOnboarding = needsLanguageOnboarding;
    setAuthSession((prev) =>
      prev
        ? {
            ...prev,
            preferredLanguage: updatedUser.preferredLanguage ?? lang,
            languageOnboarded: true,
          }
        : prev
    );
    if (wasOnboarding) {
      setActiveSection('dashboard');
      setWelcomeState({ isFirstTime: true });
      setLocationHash('dashboard', true);
      void refreshMetrics();
    }
    pushToast(`Language preference saved (${lang}).`);
  }

  function handleSelectSubject(
    subjectId: string,
    destination: AppSection,
    _subTab?: string,
    conceptId?: string
  ) {
    setActiveSubjectId(subjectId);
    setReviewAssessmentId(null);
    if (destination === 'practice') {
      setPracticeConceptId(conceptId);
      setPracticeDocumentId(undefined);
    } else if (destination === 'study') {
      setStudyConceptId(conceptId);
    } else if (conceptId) {
      setStudyConceptId(conceptId);
    }
    setActiveSection(destination);
  }

  async function handleCreateSubject(params: {
    name: string;
    category: string;
    level: string;
    description: string;
  }) {
    setAppError('');
    try {
      const created = await createSubjectApi(params);
      setSubjects((prev) => [created, ...prev]);
      setActiveSubjectId(created.id);
      pushToast(`Created subject "${created.name}".`);
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Unable to create subject.';
      setAppError(msg);
      pushToast(msg, 'error');
    }
  }

  async function handleRenameSubject(subjectId: string, newName: string) {
    setAppError('');
    try {
      const updated = await updateSubjectApi(subjectId, { name: newName });
      setSubjects((prev) => prev.map((s) => (s.id === subjectId ? updated : s)));
      pushToast(`Renamed subject to "${newName}".`);
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Unable to rename subject.';
      setAppError(msg);
      pushToast(msg, 'error');
    }
  }

  async function handleChangeCategory(subjectId: string, newCategory: string) {
    setAppError('');
    try {
      const updated = await updateSubjectApi(subjectId, { category: newCategory });
      setSubjects((prev) => prev.map((s) => (s.id === subjectId ? updated : s)));
      pushToast('Updated subject category.');
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Unable to update subject category.';
      setAppError(msg);
      pushToast(msg, 'error');
    }
  }

  async function handleDeleteSubject(subjectId: string) {
    setAppError('');
    try {
      await deleteSubjectApi(subjectId);
      setSubjects((prev) => {
        const remaining = prev.filter((s) => s.id !== subjectId);
        if (activeSubjectId === subjectId) {
          setActiveSubjectId(remaining[0]?.id ?? '');
        }
        return remaining;
      });
      pushToast('Subject deleted.');
      void refreshMetrics();
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Unable to delete subject.';
      setAppError(msg);
      pushToast(msg, 'error');
    }
  }

  async function handleDeleteMaterial(subjectId: string, materialId: string) {
    setAppError('');
    try {
      const updated = await deleteMaterialApi(subjectId, materialId);
      handleUpdateSubject(updated);
      pushToast('Uploaded material removed.');
      void refreshMetrics();
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Unable to delete uploaded material.';
      setAppError(msg);
      pushToast(msg, 'error');
    }
  }

  async function handleReplaceMaterial(subjectId: string, materialId: string, file: File) {
    setAppError('');
    try {
      const lower = file.name.toLowerCase();
      let textContent: string | undefined;
      let base64Data: string | undefined;
      if (lower.endsWith('.txt') || lower.endsWith('.md')) {
        textContent = await file.text();
      } else {
        base64Data = await new Promise<string>((resolve, reject) => {
          const reader = new FileReader();
          reader.onload = () => {
            const raw = String(reader.result ?? '');
            const idx = raw.indexOf(',');
            resolve(idx >= 0 ? raw.slice(idx + 1) : raw);
          };
          reader.onerror = () => reject(new Error('Failed to read replacement file.'));
          reader.readAsDataURL(file);
        });
      }
      const updated = await replaceMaterialApi(subjectId, materialId, {
        fileName: file.name,
        mimeType: file.type || 'application/pdf',
        base64Data,
        textContent,
      });
      handleUpdateSubject(updated);
      pushToast(`Replaced material with "${file.name}".`);
      void refreshMetrics();
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Unable to replace uploaded material.';
      setAppError(msg);
      pushToast(msg, 'error');
      throw err;
    }
  }

  async function handleReprocessMaterial(subjectId: string, materialId: string) {
    setAppError('');
    try {
      const updated = await reprocessMaterialApi(subjectId, materialId);
      handleUpdateSubject(updated);
      pushToast('Reprocessed material extraction and concepts.');
      void refreshMetrics();
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Unable to reprocess material.';
      setAppError(msg);
      pushToast(msg, 'error');
      throw err;
    }
  }

  function handleUpdateSubject(updated: Subject) {
    setSubjects((prev) => {
      const exists = prev.some((s) => s.id === updated.id);
      if (!exists) return [updated, ...prev];
      return prev.map((s) => (s.id === updated.id ? updated : s));
    });
    void refreshMetrics();
  }

  async function handleUpdateConceptMastery(
    subjectId: string,
    conceptId: string,
    mastery: number,
    status: ConceptNode['status']
  ) {
    setAppError('');
    try {
      const updated = await updateConceptProgressApi(subjectId, conceptId, {
        mastery,
        status,
        lastReviewedAt: new Date().toISOString(),
        incrementPractice: true,
        action: 'studied',
      });
      handleUpdateSubject(updated);
    } catch (err) {
      setAppError(err instanceof Error ? err.message : 'Unable to update concept mastery.');
    }
  }

  async function handleAddConcept(
    subjectId: string,
    concept: {
      name: string;
      topic: string;
      summary: string;
      difficulty: DifficultyLevel;
      prerequisites: string[];
    }
  ) {
    setAppError('');
    try {
      const updated = await addConceptApi(subjectId, concept);
      handleUpdateSubject(updated);
      pushToast(`Added concept "${concept.name}".`);
    } catch (err) {
      setAppError(err instanceof Error ? err.message : 'Unable to add concept.');
    }
  }

  function handleStudyConcept(subjectId: string, conceptId: string) {
    setActiveSubjectId(subjectId);
    setStudyConceptId(conceptId);
    setActiveSection('study');
  }

  function handlePracticeConcept(subjectId: string, conceptId: string) {
    setActiveSubjectId(subjectId);
    setPracticeConceptId(conceptId);
    setPracticeDocumentId(undefined);
    setReviewAssessmentId(null);
    setActiveSection('practice');
  }

  function handlePracticeMaterial(subjectId: string, documentId: string) {
    setActiveSubjectId(subjectId);
    setPracticeConceptId(undefined);
    setPracticeDocumentId(documentId);
    setReviewAssessmentId(null);
    setActiveSection('practice');
  }

  async function handleMarkRevisionSessionComplete(
    subjectId: string,
    conceptId: string,
    cadenceDays: number
  ) {
    const subj = subjects.find((s) => s.id === subjectId);
    const target = subj?.concepts.find((c) => c.id === conceptId);
    if (!target) return;

    const now = new Date();
    const nowIso = now.toISOString();
    const nextIso = new Date(
      now.getTime() + Math.max(1, cadenceDays) * 24 * 60 * 60 * 1000
    ).toISOString();
    const nextMastery = Math.min(100, target.mastery + 12);
    const nextStatus: ConceptNode['status'] = nextMastery >= 75 ? 'mastered' : 'in_progress';

    try {
      const updated = await updateConceptProgressApi(subjectId, conceptId, {
        mastery: nextMastery,
        status: nextStatus,
        lastReviewedAt: nowIso,
        nextRevisionAt: nextIso,
        incrementPractice: true,
        action: 'completed',
        note: `Completed review (${cadenceDays}d interval)`,
      });
      handleUpdateSubject(updated);
      pushToast(`Marked "${target.name}" revision complete.`);
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Unable to save revision session.';
      setAppError(msg);
      pushToast(msg, 'error');
    }
  }

  async function handleRescheduleRevision(
    subjectId: string,
    conceptId: string,
    nextRevisionAt: string,
    note?: string
  ) {
    try {
      const updated = await rescheduleRevisionApi({
        subjectId,
        conceptId,
        nextRevisionAt,
        note,
      });
      handleUpdateSubject(updated);
      pushToast(`Rescheduled revision to ${nextRevisionAt.slice(0, 10)}.`);
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Unable to reschedule revision.';
      setAppError(msg);
      pushToast(msg, 'error');
    }
  }

  async function handleApplyAutoScheduleDates(
    updates: Array<{ subjectId: string; conceptId: string; nextRevisionAt: string }>
  ) {
    if (updates.length === 0) return;
    const nowIso = new Date().toISOString();
    const updateMap = new Map<string, string>();
    for (const u of updates) {
      updateMap.set(`${u.subjectId}:${u.conceptId}`, u.nextRevisionAt);
    }

    setSubjects((prev) =>
      prev.map((s) => {
        let changed = false;
        const nextConcepts = s.concepts.map((c) => {
          const nextRev = updateMap.get(`${s.id}:${c.id}`);
          if (!nextRev || c.nextRevisionAt === nextRev) return c;
          changed = true;
          return { ...c, nextRevisionAt: nextRev };
        });
        return changed ? { ...s, updatedAt: nowIso, concepts: nextConcepts } : s;
      })
    );

    try {
      await applyAutoScheduleApi(updates);
      pushToast('Revision dates synchronized.');
    } catch (err) {
      setAppError(err instanceof Error ? err.message : 'Unable to persist auto-schedule dates.');
    }
  }

  const showFloatingVoice =
    Boolean(authSession && !needsLanguageOnboarding) &&
    (activeSection === 'dashboard' ||
      activeSection === 'study' ||
      activeSection === 'practice' ||
      activeSection === 'tutor');

  return (
    <>
      {(isSplashVisible || isHydratingSession) && <AppLoadingScreen reducedMotion={reducedMotion} />}

      {thankYouState && !authSession ? (
        <ThankYouScreen
          wasDemo={thankYouState.wasDemo}
          reducedMotion={reducedMotion}
          onReturnToLogin={() => setThankYouState(null)}
        />
      ) : !authSession ? (
        <LoginView
          theme={theme}
          reducedMotion={reducedMotion}
          onToggleTheme={() => setTheme((t) => (t === 'dark' ? 'light' : 'dark'))}
          onToggleReducedMotion={() => setReducedMotion((r) => !r)}
          onSignIn={handleSignIn}
        />
      ) : needsLanguageOnboarding ? (
        <LanguageOnboardingModal
          isOpen
          studentName={authSession.name}
          studentEmail={authSession.email}
          isDemo={authSession.isDemo}
          initialLanguage={authSession.preferredLanguage}
          onConfirmLanguage={handleConfirmLanguage}
          onCancelSetup={() => executeSignOut(false)}
        />
      ) : welcomeState ? (
        <WelcomeScreen
          studentName={authSession.name}
          isFirstTime={welcomeState.isFirstTime}
          isDemo={authSession.isDemo}
          language={activeLanguage}
          subscription={subscription}
          reducedMotion={reducedMotion}
          onContinue={() => setWelcomeState(null)}
        />
      ) : (
        <div className="min-h-screen bg-[#F3F5F8] dark:bg-[#171B21] text-[#171B21] dark:text-[#F0F3F6] cb-neural-grid flex">
          <SidebarNav
            activeSection={activeSection}
            collapsed={sidebarCollapsed}
            mobileOpen={mobileNavOpen}
            onCloseMobile={() => setMobileNavOpen(false)}
            onNavigate={(section) => {
              setReviewAssessmentId(null);
              setActiveSection(section);
            }}
          />

          <div className="flex-1 min-w-0 flex flex-col">
            <TopBar
              activeSection={activeSection}
              theme={theme}
              reducedMotion={reducedMotion}
              language={activeLanguage}
              session={authSession}
              sidebarCollapsed={sidebarCollapsed}
              mobileNavOpen={mobileNavOpen}
              onToggleSidebar={() => setSidebarCollapsed((c) => !c)}
              onToggleMobileNav={() => setMobileNavOpen((o) => !o)}
              onNavigate={(section) => {
                setReviewAssessmentId(null);
                setActiveSection(section);
              }}
              onOpenAddSubject={() => setIsAddModalOpen(true)}
              onToggleTheme={() => setTheme((t) => (t === 'dark' ? 'light' : 'dark'))}
              onToggleReducedMotion={() => setReducedMotion((r) => !r)}
              onSignOut={() => setSignOutConfirmOpen(true)}
            />

            {authSession.isDemo && (
              <div
                data-testid="demo-workspace-banner"
                className="bg-amber-500/10 border-b border-amber-500/25 px-4 sm:px-6 lg:px-8 py-2.5 flex flex-wrap items-center justify-between gap-3"
              >
                <div className="text-xs text-amber-900 dark:text-amber-200 flex items-center gap-2">
                  <span className="px-2 py-0.5 rounded bg-amber-500/20 border border-amber-500/40 font-mono text-[10px] font-semibold uppercase">
                    Demo Sandbox
                  </span>
                  <span>
                    Exploring sample workspace ({authSession.name}). Actions are isolated from real student accounts.
                  </span>
                </div>
                <button
                  type="button"
                  onClick={() => void executeSignOut(true)}
                  data-testid="banner-exit-demo"
                  className="px-3 py-1 rounded-lg text-xs font-semibold bg-amber-600 hover:bg-amber-500 text-white transition-colors"
                >
                  Exit Demo
                </button>
              </div>
            )}

            <motion.main
              key={activeSection}
              initial={reducedMotion ? false : { opacity: 0, y: 6 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.2 }}
              className="flex-1 w-full max-w-[1360px] mx-auto px-4 sm:px-6 lg:px-8 py-6 sm:py-8"
            >
              {appError && (
                <div
                  role="alert"
                  className="mb-5 p-3.5 text-xs sm:text-sm text-rose-700 dark:text-rose-200 bg-rose-50 dark:bg-rose-950/60 border border-rose-300 dark:border-rose-500/40 rounded-xl"
                >
                  {appError}
                </div>
              )}

              {activeSection === 'dashboard' && (
                <DashboardView
                  subjects={subjects}
                  metrics={dashboardMetrics}
                  subscription={subscription}
                  studentName={authSession.name}
                  theme={theme}
                  reducedMotion={reducedMotion}
                  onSelectSubject={handleSelectSubject}
                  onOpenAddSubject={() => setIsAddModalOpen(true)}
                  onNavigate={(section) => setActiveSection(section)}
                />
              )}

              {activeSection === 'subjects' && (
                <MySubjectsView
                  subjects={subjects}
                  selectedSubjectId={activeSubjectId}
                  onRenameSubject={handleRenameSubject}
                  onChangeCategory={handleChangeCategory}
                  onDeleteSubject={handleDeleteSubject}
                  onDeleteMaterial={handleDeleteMaterial}
                  onReplaceMaterial={handleReplaceMaterial}
                  onReprocessMaterial={handleReprocessMaterial}
                  onPracticeMaterial={handlePracticeMaterial}
                  onSelectSubject={handleSelectSubject}
                  onOpenAddSubject={() => setIsAddModalOpen(true)}
                />
              )}

              {activeSection === 'graph' && (
                <KnowledgeGraphView
                  subjects={subjects}
                  activeSubjectId={activeSubjectId}
                  theme={theme}
                  reducedMotion={reducedMotion}
                  onChangeSubject={(id) => setActiveSubjectId(id)}
                  onUpdateConceptMastery={handleUpdateConceptMastery}
                  onAddConcept={handleAddConcept}
                  onStudyConcept={handleStudyConcept}
                  onPracticeConcept={handlePracticeConcept}
                  onNavigate={(section) => setActiveSection(section)}
                />
              )}

              {activeSection === 'study' && (
                <StudyWorkspaceView
                  subjects={subjects}
                  activeSubjectId={activeSubjectId}
                  initialConceptId={studyConceptId}
                  language={activeLanguage}
                  onChangeSubject={(id) => setActiveSubjectId(id)}
                  onChangeLanguage={(lang) => void handleConfirmLanguage(lang)}
                  onUpdateSubject={handleUpdateSubject}
                  onPracticeConcept={handlePracticeConcept}
                  onNavigate={(section) => setActiveSection(section)}
                />
              )}

              {activeSection === 'practice' && (
                <PracticeZoneView
                  subjects={subjects}
                  activeSubjectId={activeSubjectId}
                  initialConceptId={practiceConceptId}
                  initialDocumentId={practiceDocumentId}
                  activeReviewAssessmentId={reviewAssessmentId}
                  language={activeLanguage}
                  onChangeSubject={(id) => setActiveSubjectId(id)}
                  onUpdateSubject={handleUpdateSubject}
                  onOpenRevision={(sid, cid) => {
                    setActiveSubjectId(sid);
                    setStudyConceptId(cid);
                    setReviewAssessmentId(null);
                    setActiveSection('planner');
                  }}
                  onOpenStudy={(sid, cid) => {
                    setReviewAssessmentId(null);
                    handleStudyConcept(sid, cid);
                  }}
                  onOpenAssessmentReview={(assessmentId) => {
                    setActiveSection('practice');
                    setReviewAssessmentId(assessmentId);
                  }}
                  onCloseAssessmentReview={() => setReviewAssessmentId(null)}
                  onReturnToDashboard={() => {
                    setReviewAssessmentId(null);
                    setActiveSection('dashboard');
                  }}
                />
              )}

              {activeSection === 'planner' && (
                <RevisionPlannerView
                  subjects={subjects}
                  metrics={dashboardMetrics}
                  onStartRevisionInTutor={handleStudyConcept}
                  onStartPractice={handlePracticeConcept}
                  onMarkSessionComplete={handleMarkRevisionSessionComplete}
                  onRescheduleRevision={(sid, cid, nextIso, note) =>
                    void handleRescheduleRevision(sid, cid, nextIso, note)
                  }
                  onApplyAutoScheduleDates={handleApplyAutoScheduleDates}
                  onNavigate={(section) => setActiveSection(section)}
                />
              )}

              {activeSection === 'analytics' && (
                <AnalyticsView
                  subjects={subjects}
                  metrics={dashboardMetrics}
                  theme={theme}
                  onSelectSubject={handleSelectSubject}
                />
              )}

              {activeSection === 'tutor' && (
                <div className="space-y-4">
                  <div className="border-b border-slate-200 dark:border-[#394553] pb-4">
                    <h1 className="font-display text-2xl sm:text-3xl font-bold text-slate-900 dark:text-[#F0F3F6]">
                      AI Voice Tutor
                    </h1>
                    <p className="text-xs sm:text-sm text-slate-600 dark:text-[#A3ADBA] mt-1">
                      Speak or type learning questions in English, Hindi, or Kannada backed by your uploaded materials.
                    </p>
                  </div>
                  <VoiceTutorPanel
                    subjects={subjects}
                    activeSubjectId={activeSubjectId}
                    activeConceptId={studyConceptId}
                    language={activeLanguage}
                    onChangeSubject={(id) => setActiveSubjectId(id)}
                    onChangeLanguage={(lang) => void handleConfirmLanguage(lang)}
                    onUpdateSubject={handleUpdateSubject}
                  />
                </div>
              )}

              {activeSection === 'upload' && (
                <UploadMaterialView
                  subjects={subjects}
                  defaultSubjectId={activeSubjectId}
                  onMaterialSaved={(savedSubject, _isNew, hasMorePending) => {
                    handleUpdateSubject(savedSubject);
                    setActiveSubjectId(savedSubject.id);
                    pushToast(`Saved extracted concepts to "${savedSubject.name}".`);
                    if (!hasMorePending) {
                      setActiveSection('study');
                    }
                  }}
                  onDeleteMaterial={(sid, mid) => void handleDeleteMaterial(sid, mid)}
                  onReplaceMaterial={handleReplaceMaterial}
                  onReprocessMaterial={handleReprocessMaterial}
                  onPracticeMaterial={handlePracticeMaterial}
                />
              )}

              {activeSection === 'pricing' && (
                <div className="space-y-5">
                  <div className="border-b border-slate-200 dark:border-[#394553] pb-4">
                    <h1 className="font-display text-2xl sm:text-3xl font-bold text-slate-900 dark:text-[#F0F3F6]">
                      Subscription, 15-Day Free Trial &amp; Billing
                    </h1>
                    <p className="text-xs sm:text-sm text-slate-600 dark:text-[#A3ADBA] mt-1">
                      Manage your ConceptBridge AI plan, upgrade securely via Razorpay, inspect billing history, or cancel anytime.
                    </p>
                  </div>
                  <PricingView
                    subscription={subscription}
                    isAuthenticated
                    studentName={authSession.name}
                    studentEmail={authSession.email}
                    reducedMotion={reducedMotion}
                    onSubscriptionUpdated={(next) => {
                      setSubscription(next);
                      pushToast(`Subscription updated: ${next.planName} (${next.status}).`);
                    }}
                    onContinueDashboard={() => setActiveSection('dashboard')}
                  />
                </div>
              )}

              {activeSection === 'settings' && (
                <SettingsView
                  session={authSession}
                  subscription={subscription}
                  language={activeLanguage}
                  theme={theme}
                  reducedMotion={reducedMotion}
                  onChangeLanguage={handleConfirmLanguage}
                  onOpenPricing={() => setActiveSection('pricing')}
                  onToggleTheme={() => setTheme((t) => (t === 'dark' ? 'light' : 'dark'))}
                  onToggleReducedMotion={() => setReducedMotion((r) => !r)}
                  onSignOut={() => setSignOutConfirmOpen(true)}
                />
              )}
            </motion.main>
          </div>

          <ConfirmDialog
            isOpen={signOutConfirmOpen}
            title={authSession.isDemo ? 'Exit Demo Workspace?' : 'Sign out of ConceptBridge AI?'}
            description={
              authSession.isDemo
                ? 'Active audio playback will stop and you will return to the public login page.'
                : 'Your saved subjects, progress, and subscription status remain stored securely. Active voice playback will stop cleanly.'
            }
            confirmLabel={authSession.isDemo ? 'Exit Demo' : 'Sign Out'}
            tone="neutral"
            onConfirm={() => void executeSignOut(true)}
            onCancel={() => setSignOutConfirmOpen(false)}
          />

          <AddSubjectModal
            isOpen={isAddModalOpen}
            existingSubjectNames={subjects.map((s) => s.name)}
            reducedMotion={reducedMotion}
            onClose={() => setIsAddModalOpen(false)}
            onCreateSubject={handleCreateSubject}
          />

          {showFloatingVoice && (
            <FloatingVoiceAssistant
              subjects={subjects}
              activeSubjectId={activeSubjectId}
              activeConceptId={studyConceptId}
              language={activeLanguage}
              onChangeSubject={(id) => setActiveSubjectId(id)}
              onChangeLanguage={(lang) => void handleConfirmLanguage(lang)}
              onUpdateSubject={handleUpdateSubject}
            />
          )}

          <ToastContainer
            toasts={toasts}
            onDismiss={(id) => setToasts((prev) => prev.filter((t) => t.id !== id))}
          />
        </div>
      )}
      {(!authSession || needsLanguageOnboarding) && (
        <ToastContainer
          toasts={toasts}
          onDismiss={(id) => setToasts((prev) => prev.filter((t) => t.id !== id))}
        />
      )}
    </>
  );
}

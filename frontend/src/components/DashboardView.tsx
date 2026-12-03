import {
  Activity,
  ArrowRight,
  Award,
  BookOpen,
  CalendarClock,
  CheckCircle2,
  Clock,
  Flame,
  Hourglass,
  Plus,
  Sparkles,
  Timer,
  Upload,
} from 'lucide-react';
import { motion } from 'motion/react';
import { lazy, Suspense, useEffect, useMemo, useState } from 'react';
import type { DashboardMetrics, Subject, SubscriptionStatus } from '../types/learning';
import { computeSubjectMetrics, detectConceptGaps } from '../utils/learningEngine';
import { generateSmartRevisionPlan } from '../utils/revisionPlanner';
import { getTimeOfDayGreeting, type ThemeMode } from '../utils/uiPreferences';
import type { AppSection } from './TopBar';

const DashboardProgress3D = lazy(() => import('./three/DashboardProgress3D'));

interface DashboardViewProps {
  subjects: Subject[];
  metrics: DashboardMetrics | null;
  subscription?: SubscriptionStatus | null;
  studentName: string;
  theme: ThemeMode;
  reducedMotion: boolean;
  onSelectSubject: (
    subjectId: string,
    destination: AppSection,
    subTab?: string,
    conceptId?: string
  ) => void;
  onOpenAddSubject: () => void;
  onNavigate: (section: AppSection) => void;
}

function formatCountdown(targetIso?: string | null, nowMs: number = Date.now()): string {
  if (!targetIso) return 'No scheduled date';
  const diffMs = new Date(targetIso).getTime() - nowMs;
  if (Number.isNaN(diffMs)) return 'Scheduled';
  if (diffMs <= 0) return 'Due now';
  const totalSec = Math.floor(diffMs / 1000);
  const days = Math.floor(totalSec / 86400);
  const hours = Math.floor((totalSec % 86400) / 3600);
  const mins = Math.floor((totalSec % 3600) / 60);
  if (days > 0) return `${days}d ${hours}h ${mins}m`;
  const secs = totalSec % 60;
  return `${hours}h ${mins}m ${secs}s`;
}

function formatDurationMinutes(minutes: number): string {
  if (minutes < 60) return `${minutes} min`;
  const hrs = Math.floor(minutes / 60);
  const rem = minutes % 60;
  return rem > 0 ? `${hrs}h ${rem}m` : `${hrs}h`;
}

export function DashboardView({
  subjects,
  metrics,
  subscription,
  studentName,
  theme,
  reducedMotion,
  onSelectSubject,
  onOpenAddSubject,
  onNavigate,
}: DashboardViewProps) {
  const [selectedStream, setSelectedStream] = useState<string>('All');
  const [nowMs, setNowMs] = useState<number>(() => Date.now());

  useEffect(() => {
    const timer = window.setInterval(() => setNowMs(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, []);

  const greeting = useMemo(() => getTimeOfDayGreeting(studentName), [studentName]);

  const subjectMetricsList = useMemo(() => {
    return subjects.map((subject) => ({
      subject,
      metrics: computeSubjectMetrics(subject),
      gaps: detectConceptGaps(subject.concepts, subject.assessments),
    }));
  }, [subjects]);

  const categories = useMemo(
    () => ['All', ...Array.from(new Set(subjects.map((s) => s.category)))],
    [subjects]
  );

  const filteredSubjects = useMemo(
    () => (selectedStream === 'All' ? subjectMetricsList : subjectMetricsList.filter((i) => i.subject.category === selectedStream)),
    [subjectMetricsList, selectedStream]
  );

  const overallStats = useMemo(() => {
    const count = subjectMetricsList.length;
    const totalConcepts = subjectMetricsList.reduce((sum, i) => sum + i.subject.concepts.length, 0);
    const mastered = subjectMetricsList.reduce((sum, i) => sum + i.metrics.masteredCount, 0);
    const revision = subjectMetricsList.reduce((sum, i) => sum + i.metrics.revisionCount, 0);
    const gaps = subjectMetricsList.reduce((sum, i) => sum + i.gaps.length, 0);
    const avgProgress =
      count === 0
        ? 0
        : Math.round(subjectMetricsList.reduce((sum, i) => sum + i.metrics.progressPercent, 0) / count);
    return { count, totalConcepts, mastered, revision, gaps, avgProgress };
  }, [subjectMetricsList]);

  const revisionPlan = useMemo(
    () => generateSmartRevisionPlan(subjects, { dailyCapacity: 4, horizonDays: 7 }),
    [subjects]
  );

  const nextRevisionSession = revisionPlan.priorityQueue[0] ?? null;

  const recommendedNext = useMemo(() => {
    const prioritized = [...subjectMetricsList].sort(
      (a, b) => b.gaps.length - a.gaps.length || a.metrics.progressPercent - b.metrics.progressPercent
    );
    return prioritized[0] ?? null;
  }, [subjectMetricsList]);

  const weeklyChart = metrics?.weeklyLearningChart ?? [];
  const maxWeeklyActions = Math.max(1, ...weeklyChart.map((d) => d.actions));

  // Daily progress based on today's recorded DB actions vs daily target of 4 study actions
  const dailyActions = metrics?.todayActionsCount ?? 0;
  const dailyGoalPct = Math.min(100, Math.round((dailyActions / 4) * 100));

  return (
    <div className="space-y-7">
      {/* 1 & 2. Hero: Welcome + Daily Progress + Interactive 3D Educational Core */}
      <motion.section
        initial={reducedMotion ? false : { opacity: 0, y: 10 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.25 }}
        className="cb-steel-card rounded-2xl p-6 sm:p-8 relative overflow-hidden"
      >
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-center">
          <div className="lg:col-span-7 space-y-5">
            <div>
              <div className="inline-flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wider text-slate-600 dark:text-[#A8B5C4] mb-2">
                <Sparkles className="w-3.5 h-3.5" />
                <span>Personalized 3D Learning Workspace</span>
              </div>
              <h1
                data-testid="dashboard-greeting"
                className="font-display text-2xl sm:text-3xl font-bold text-slate-900 dark:text-[#F0F3F6] tracking-tight"
              >
                {greeting}
              </h1>
              <p className="text-xs sm:text-sm text-slate-600 dark:text-[#A3ADBA] mt-1.5 max-w-xl leading-relaxed">
                Live telemetry computed directly from your uploaded materials, concept mastery, assessments, and spaced repetition schedule.
              </p>
            </div>

            {/* Daily Learning Progress Bar */}
            <div className="rounded-xl bg-slate-50 dark:bg-[#20262E] border border-slate-200 dark:border-[#394553] p-4 space-y-2">
              <div className="flex items-center justify-between text-xs">
                <span className="font-semibold text-slate-800 dark:text-[#F0F3F6]">
                  Daily Learning Progress
                </span>
                <span className="font-mono text-slate-600 dark:text-[#A8B5C4]">
                  {dailyActions} / 4 actions today ({metrics?.todayMinutes ?? 0} min · {dailyGoalPct}%)
                </span>
              </div>
              <div className="h-2 w-full rounded-full bg-slate-200 dark:bg-[#171B21] overflow-hidden">
                <div
                  className="h-full rounded-full bg-emerald-600 dark:bg-emerald-400 transition-all duration-300"
                  style={{ width: `${dailyGoalPct}%` }}
                />
              </div>
            </div>

            {/* Recommended Next Learning Activity */}
            {recommendedNext && (
              <div className="rounded-xl bg-slate-50 dark:bg-[#20262E] border border-slate-200 dark:border-[#394553] p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                <div className="min-w-0">
                  <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-500 dark:text-[#A8B5C4]">
                    Recommended Next Learning Activity
                  </div>
                  <div className="text-sm font-semibold text-slate-900 dark:text-[#F0F3F6] truncate mt-0.5">
                    {recommendedNext.subject.name}: {recommendedNext.metrics.nextRecommendedActivity.label}
                  </div>
                  <p className="text-xs text-slate-600 dark:text-[#A3ADBA] truncate">
                    {recommendedNext.metrics.nextRecommendedActivity.detail}
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => {
                    const act = recommendedNext.metrics.nextRecommendedActivity;
                    if (act.actionType === 'upload') onSelectSubject(recommendedNext.subject.id, 'upload');
                    else if (act.actionType === 'assessment') onSelectSubject(recommendedNext.subject.id, 'practice', undefined, act.conceptId);
                    else onSelectSubject(recommendedNext.subject.id, 'study', 'explain', act.conceptId);
                  }}
                  className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg text-xs font-semibold bg-slate-900 hover:bg-slate-800 dark:bg-[#A8B5C4] dark:hover:bg-[#F0F3F6] text-white dark:text-[#171B21] shrink-0"
                >
                  <span>Start Now</span>
                  <ArrowRight className="w-3.5 h-3.5" />
                </button>
              </div>
            )}

            <div className="flex flex-wrap items-center gap-3">
              <button
                type="button"
                onClick={() => onNavigate('upload')}
                className="inline-flex items-center gap-2 px-4 py-2 text-xs sm:text-sm font-medium rounded-xl bg-white dark:bg-[#20262E] border border-slate-300 dark:border-[#394553] text-slate-800 dark:text-[#F0F3F6] hover:border-slate-400 dark:hover:border-[#536273]"
              >
                <Upload className="w-4 h-4" />
                <span>Upload PDF / PPTX / Image</span>
              </button>
              <button
                type="button"
                onClick={onOpenAddSubject}
                className="inline-flex items-center gap-2 px-4 py-2 text-xs sm:text-sm font-semibold rounded-xl bg-slate-900 hover:bg-slate-800 dark:bg-[#35BFA0] dark:hover:bg-[#47d1b2] text-white dark:text-[#171B21]"
              >
                <Plus className="w-4 h-4" />
                <span>New Subject</span>
              </button>
            </div>

            {/* Real Subscription / 15-Day Free Trial Status Strip */}
            {subscription && !subscription.isDemo && (
              <div
                data-testid="dashboard-subscription-banner"
                className={`rounded-xl p-3.5 border flex flex-wrap items-center justify-between gap-3 text-xs ${
                  subscription.status === 'expired' || subscription.trialApproachingExpiry
                    ? 'bg-amber-500/10 border-amber-500/35 text-amber-900 dark:text-amber-200'
                    : 'bg-slate-50 dark:bg-[#20262E] border-slate-200 dark:border-[#394553] text-slate-700 dark:text-[#A8B5C4]'
                }`}
              >
                <div className="space-y-0.5">
                  <div className="font-semibold text-slate-900 dark:text-[#F0F3F6]">
                    {subscription.isTrial
                      ? `15-Day Free Trial · ${subscription.trialDaysRemaining} day(s) remaining`
                      : subscription.status === 'expired'
                        ? 'Free Trial Expired — History Preserved'
                        : `${subscription.planName} (${subscription.status})`}
                  </div>
                  <div className="text-[11px] opacity-90">
                    {subscription.status === 'expired'
                      ? 'Upgrade to resume AI Tutor, adaptive explanations, and new quizzes.'
                      : subscription.trialApproachingExpiry
                        ? 'Your trial ends soon. Upgrade anytime to keep uninterrupted access.'
                        : subscription.isTrial
                          ? `Trial ends ${subscription.trialExpiresAt?.slice(0, 10) || ''}`
                          : subscription.policyExplanation}
                  </div>
                </div>
                <button
                  type="button"
                  data-testid="dashboard-upgrade-cta"
                  onClick={() => onNavigate('pricing')}
                  className="px-3.5 py-1.5 rounded-lg text-xs font-semibold bg-slate-900 dark:bg-[#35BFA0] text-white dark:text-[#171B21] shrink-0"
                >
                  {subscription.status === 'active' && !subscription.cancelAtPeriodEnd
                    ? 'Manage Plan'
                    : 'Upgrade Plan'}
                </button>
              </div>
            )}
          </div>

          {/* Right: 3D Orbital Core */}
          <div className="lg:col-span-5">
            <div className="rounded-2xl bg-slate-100 dark:bg-[#171B21] border border-slate-200 dark:border-[#394553] p-3">
              <Suspense
                fallback={
                  <div className="h-56 flex items-center justify-center text-xs text-slate-500 dark:text-[#A3ADBA]">
                    Loading 3D workspace core...
                  </div>
                }
              >
                <DashboardProgress3D
                  subjects={subjects}
                  overallMastery={overallStats.avgProgress}
                  totalGaps={overallStats.gaps}
                  theme={theme}
                  reducedMotion={reducedMotion}
                  onSelectSubject={(sid) => onSelectSubject(sid, 'graph')}
                />
              </Suspense>
              <div className="text-center text-[11px] text-slate-500 dark:text-[#A3ADBA] mt-1">
                Interactive 3D Core ({overallStats.avgProgress}% Mastery) · Click sphere to open Knowledge Graph
              </div>
            </div>
          </div>
        </div>
      </motion.section>

      {/* 3–8. Real KPI Metric Cards */}
      <section aria-label="Key learning metrics" className="grid grid-cols-2 md:grid-cols-3 xl:grid-cols-6 gap-4">
        <div className="cb-steel-card rounded-xl p-4 space-y-1">
          <div className="flex items-center justify-between text-xs text-slate-500 dark:text-[#A3ADBA]">
            <span>Total Subjects</span>
            <BookOpen className="w-4 h-4 text-slate-400 dark:text-[#A8B5C4]" />
          </div>
          <div className="font-display text-2xl font-bold text-slate-900 dark:text-[#F0F3F6] tabular-nums">
            {overallStats.count}
          </div>
          <div className="text-[11px] text-slate-500 dark:text-[#A3ADBA]">
            {overallStats.totalConcepts} concepts mapped
          </div>
        </div>

        <div className="cb-steel-card rounded-xl p-4 space-y-1">
          <div className="flex items-center justify-between text-xs text-slate-500 dark:text-[#A3ADBA]">
            <span>Concepts Mastered</span>
            <CheckCircle2 className="w-4 h-4 text-emerald-500" />
          </div>
          <div className="font-display text-2xl font-bold text-emerald-600 dark:text-emerald-400 tabular-nums">
            {overallStats.mastered}
          </div>
          <div className="text-[11px] text-slate-500 dark:text-[#A3ADBA]">
            Avg score: {overallStats.avgProgress}%
          </div>
        </div>

        <div className="cb-steel-card rounded-xl p-4 space-y-1">
          <div className="flex items-center justify-between text-xs text-slate-500 dark:text-[#A3ADBA]">
            <span>Needs Revision</span>
            <CalendarClock className="w-4 h-4 text-amber-500" />
          </div>
          <div className="font-display text-2xl font-bold text-amber-600 dark:text-amber-400 tabular-nums">
            {overallStats.revision}
          </div>
          <button
            type="button"
            onClick={() => onNavigate('planner')}
            className="text-[11px] font-medium text-slate-700 dark:text-[#A8B5C4] hover:underline"
          >
            View schedule →
          </button>
        </div>

        <div className="cb-steel-card rounded-xl p-4 space-y-1">
          <div className="flex items-center justify-between text-xs text-slate-500 dark:text-[#A3ADBA]">
            <span>Study Streak</span>
            <Flame className="w-4 h-4 text-amber-500" />
          </div>
          <div className="font-display text-2xl font-bold text-slate-900 dark:text-[#F0F3F6] tabular-nums">
            {metrics?.studyStreakDays ?? 0}d
          </div>
          <div className="text-[11px] text-slate-500 dark:text-[#A3ADBA]">
            Consecutive active days
          </div>
        </div>

        <div className="cb-steel-card rounded-xl p-4 space-y-1">
          <div className="flex items-center justify-between text-xs text-slate-500 dark:text-[#A3ADBA]">
            <span>Learning Time</span>
            <Clock className="w-4 h-4 text-sky-400" />
          </div>
          <div className="font-display text-2xl font-bold text-slate-900 dark:text-[#F0F3F6] tabular-nums">
            {formatDurationMinutes(metrics?.learningMinutesTotal ?? 0)}
          </div>
          <div className="text-[11px] text-slate-500 dark:text-[#A3ADBA]">
            Recorded sessions total
          </div>
        </div>

        <div className="cb-steel-card rounded-xl p-4 space-y-1">
          <div className="flex items-center justify-between text-xs text-slate-500 dark:text-[#A3ADBA]">
            <span>Next Revision</span>
            <Timer className="w-4 h-4 text-[#A8B5C4]" />
          </div>
          <div
            data-testid="next-revision-countdown"
            className="font-mono text-base sm:text-lg font-bold text-slate-900 dark:text-[#F0F3F6] tabular-nums pt-1 truncate"
          >
            {nextRevisionSession
              ? formatCountdown(nextRevisionSession.concept.nextRevisionAt ?? new Date().toISOString(), nowMs)
              : 'Up to date'}
          </div>
          <div className="text-[11px] text-slate-500 dark:text-[#A3ADBA] truncate">
            {nextRevisionSession ? nextRevisionSession.concept.name : 'All concepts reviewed'}
          </div>
        </div>
      </section>

      {/* 9 & 10. Weekly Learning Graph + Subject Performance Chart */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        <section className="lg:col-span-6 cb-steel-card rounded-2xl p-6 space-y-4">
          <div className="flex items-center justify-between">
            <div>
              <h2 className="font-display text-base font-semibold text-slate-900 dark:text-[#F0F3F6]">
                Weekly Learning Activity
              </h2>
              <p className="text-xs text-slate-500 dark:text-[#A3ADBA]">
                Recorded study actions across the past 7 days
              </p>
            </div>
            <button
              type="button"
              onClick={() => onNavigate('analytics')}
              className="text-xs font-medium text-slate-700 dark:text-[#A8B5C4] hover:underline"
            >
              Full Analytics →
            </button>
          </div>

          <div className="grid grid-cols-7 gap-2 items-end h-40 pt-4">
            {(weeklyChart.length > 0
              ? weeklyChart
              : ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'].map((label, idx) => ({
                  date: String(idx),
                  label,
                  actions: 0,
                  minutes: 0,
                }))
            ).map((d) => {
              const heightPct = d.actions === 0 ? 8 : Math.max(18, Math.round((d.actions / maxWeeklyActions) * 100));
              return (
                <div key={d.date} className="flex flex-col items-center justify-end h-full gap-1.5">
                  <span className="text-[10px] font-mono text-slate-500 dark:text-[#A3ADBA] tabular-nums">
                    {d.actions}
                  </span>
                  <div className="w-full max-w-[34px] flex-1 flex items-end bg-slate-100 dark:bg-[#171B21] rounded-lg overflow-hidden p-0.5">
                    <div
                      title={`${d.label}: ${d.actions} actions (${d.minutes} min)`}
                      className={`w-full rounded-md transition-all ${
                        d.actions > 0
                          ? 'bg-slate-800 dark:bg-[#A8B5C4]'
                          : 'bg-slate-200 dark:bg-[#252D37]'
                      }`}
                      style={{ height: `${heightPct}%` }}
                    />
                  </div>
                  <span className="text-[11px] font-medium text-slate-600 dark:text-[#A3ADBA]">
                    {d.label}
                  </span>
                </div>
              );
            })}
          </div>
        </section>

        <section className="lg:col-span-6 cb-steel-card rounded-2xl p-6 space-y-4">
          <div className="flex items-center justify-between">
            <div>
              <h2 className="font-display text-base font-semibold text-slate-900 dark:text-[#F0F3F6]">
                Subject Performance Overview
              </h2>
              <p className="text-xs text-slate-500 dark:text-[#A3ADBA]">
                Mastery percentage computed from real concept scores
              </p>
            </div>
            <button
              type="button"
              onClick={() => onNavigate('subjects')}
              className="text-xs font-medium text-slate-700 dark:text-[#A8B5C4] hover:underline"
            >
              Manage Subjects →
            </button>
          </div>

          {subjectMetricsList.length === 0 ? (
            <div className="py-10 text-center text-xs text-slate-500 dark:text-[#A3ADBA]">
              Add a subject or upload material to view subject mastery metrics.
            </div>
          ) : (
            <div className="space-y-3">
              {subjectMetricsList.slice(0, 5).map(({ subject, metrics: m }) => (
                <button
                  key={subject.id}
                  type="button"
                  onClick={() => onSelectSubject(subject.id, 'subjects')}
                  className="w-full text-left space-y-1.5 group"
                >
                  <div className="flex items-center justify-between text-xs">
                    <span className="font-medium text-slate-800 dark:text-[#F0F3F6] group-hover:underline truncate">
                      {subject.name}
                    </span>
                    <span className="font-mono text-slate-600 dark:text-[#A8B5C4] tabular-nums">
                      {m.progressPercent}% ({m.masteredCount}/{subject.concepts.length})
                    </span>
                  </div>
                  <div className="h-2 w-full rounded-full bg-slate-200 dark:bg-[#171B21] overflow-hidden">
                    <div
                      className={`h-full rounded-full ${
                        m.progressPercent >= 75
                          ? 'bg-emerald-500'
                          : m.progressPercent >= 45
                            ? 'bg-sky-400'
                            : 'bg-amber-500'
                      }`}
                      style={{ width: `${Math.max(4, m.progressPercent)}%` }}
                    />
                  </div>
                </button>
              ))}
            </div>
          )}
        </section>
      </div>

      {/* 11 & 12. Recent Activity Feed + Upcoming Revision Tasks */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        <section className="lg:col-span-6 cb-steel-card rounded-2xl p-6 space-y-4">
          <div className="flex items-center gap-2">
            <Activity className="w-4 h-4 text-slate-600 dark:text-[#A8B5C4]" />
            <h2 className="font-display text-base font-semibold text-slate-900 dark:text-[#F0F3F6]">
              Recent Activity
            </h2>
          </div>

          {!metrics || metrics.recentActivity.length === 0 ? (
            <p className="text-xs text-slate-500 dark:text-[#A3ADBA] py-6 text-center">
              No recorded study sessions yet. Complete a practice quiz, study a concept, or upload a file.
            </p>
          ) : (
            <ul className="space-y-2.5">
              {metrics.recentActivity.slice(0, 6).map((item) => (
                <li
                  key={item.id}
                  className="flex items-start justify-between gap-3 p-3 rounded-xl bg-slate-50 dark:bg-[#20262E] border border-slate-200 dark:border-[#394553]"
                >
                  <div className="min-w-0">
                    <div className="text-xs font-semibold text-slate-900 dark:text-[#F0F3F6] truncate">
                      {item.title}
                    </div>
                    <div className="text-[11px] text-slate-600 dark:text-[#A3ADBA] truncate">
                      {item.detail}
                    </div>
                  </div>
                  <span className="text-[10px] font-mono text-slate-500 dark:text-[#8E9BAA] shrink-0">
                    {item.timestamp.slice(0, 10)}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </section>

        <section className="lg:col-span-6 cb-steel-card rounded-2xl p-6 space-y-4">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2">
              <Hourglass className="w-4 h-4 text-slate-600 dark:text-[#A8B5C4]" />
              <h2 className="font-display text-base font-semibold text-slate-900 dark:text-[#F0F3F6]">
                Upcoming Revision Tasks
              </h2>
            </div>
            <button
              type="button"
              onClick={() => onNavigate('planner')}
              className="text-xs font-medium text-slate-700 dark:text-[#A8B5C4] hover:underline"
            >
              Open Planner →
            </button>
          </div>

          {revisionPlan.priorityQueue.length === 0 ? (
            <p className="text-xs text-slate-500 dark:text-[#A3ADBA] py-6 text-center">
              No revision tasks pending yet. Add concepts to generate your schedule.
            </p>
          ) : (
            <ul className="space-y-2.5">
              {revisionPlan.priorityQueue.slice(0, 5).map((task) => (
                <li
                  key={`${task.subjectId}-${task.concept.id}`}
                  className="flex items-center justify-between gap-3 p-3 rounded-xl bg-slate-50 dark:bg-[#20262E] border border-slate-200 dark:border-[#394553]"
                >
                  <div className="min-w-0">
                    <div className="text-xs font-semibold text-slate-900 dark:text-[#F0F3F6] truncate">
                      {task.concept.name}
                    </div>
                    <div className="text-[11px] text-slate-500 dark:text-[#A3ADBA] truncate">
                      {task.subjectName} · {task.cadenceDays}d interval · Mastery {task.concept.mastery}%
                    </div>
                  </div>
                  <button
                    type="button"
                    onClick={() => onSelectSubject(task.subjectId, 'study', 'explain', task.concept.id)}
                    className="px-2.5 py-1.5 rounded-lg text-[11px] font-semibold bg-slate-900 dark:bg-[#313B47] text-white dark:text-[#F0F3F6] border border-slate-700 dark:border-[#536273] shrink-0"
                  >
                    Study
                  </button>
                </li>
              ))}
            </ul>
          )}
        </section>
      </div>

      {/* Stream-filtered Active Subject Quick Cards */}
      <section className="space-y-4">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <h2 className="font-display text-base sm:text-lg font-semibold text-slate-900 dark:text-[#F0F3F6] flex items-center gap-2">
            <Award className="w-4 h-4 text-[#A8B5C4]" />
            <span>Your Study Subjects</span>
          </h2>
          <div className="flex flex-wrap gap-1.5">
            {categories.map((cat) => (
              <button
                key={cat}
                type="button"
                onClick={() => setSelectedStream(cat)}
                className={`px-3 py-1 rounded-lg text-xs font-medium border transition-colors ${
                  selectedStream === cat
                    ? 'bg-slate-900 text-white dark:bg-[#313B47] dark:text-[#F0F3F6] border-slate-700 dark:border-[#A8B5C4]'
                    : 'bg-white dark:bg-[#20262E] text-slate-600 dark:text-[#A3ADBA] border-slate-200 dark:border-[#394553]'
                }`}
              >
                {cat}
              </button>
            ))}
          </div>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-4">
          {filteredSubjects.map(({ subject, metrics: m }) => (
            <div
              key={subject.id}
              data-testid={`subject-card-${subject.id}`}
              className="cb-steel-card rounded-2xl p-5 flex flex-col justify-between gap-4 hover:border-slate-400 dark:hover:border-[#536273] transition-colors"
            >
              <div className="space-y-2">
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <span className="text-[11px] font-medium text-slate-500 dark:text-[#A8B5C4]">
                      {subject.category}
                    </span>
                    <h3 className="font-display text-base font-bold text-slate-900 dark:text-[#F0F3F6]">
                      {subject.name}
                    </h3>
                  </div>
                  <span className="px-2 py-0.5 rounded-md text-xs font-mono font-semibold bg-slate-100 dark:bg-[#20262E] border border-slate-200 dark:border-[#394553] text-slate-800 dark:text-[#F0F3F6]">
                    {m.progressPercent}%
                  </span>
                </div>
                <p className="text-xs text-slate-600 dark:text-[#A3ADBA] line-clamp-2">
                  {subject.description || `Adaptive workspace with ${subject.concepts.length} concepts.`}
                </p>
              </div>

              <div className="flex flex-wrap gap-2 pt-2 border-t border-slate-200 dark:border-[#394553]">
                <button
                  type="button"
                  onClick={() => onSelectSubject(subject.id, 'subjects')}
                  className="px-2.5 py-1.5 rounded-lg text-xs font-medium bg-slate-100 dark:bg-[#20262E] text-slate-800 dark:text-[#F0F3F6] border border-slate-200 dark:border-[#394553]"
                >
                  Open Subject
                </button>
                <button
                  type="button"
                  onClick={() => onSelectSubject(subject.id, 'study')}
                  className="px-2.5 py-1.5 rounded-lg text-xs font-medium bg-slate-900 dark:bg-[#536273] text-white"
                >
                  Study
                </button>
                <button
                  type="button"
                  onClick={() => onSelectSubject(subject.id, 'practice')}
                  className="px-2.5 py-1.5 rounded-lg text-xs font-medium bg-slate-100 dark:bg-[#20262E] text-slate-800 dark:text-[#F0F3F6] border border-slate-200 dark:border-[#394553]"
                >
                  Practice
                </button>
                <button
                  type="button"
                  onClick={() => onSelectSubject(subject.id, 'graph')}
                  className="px-2.5 py-1.5 rounded-lg text-xs font-medium bg-slate-100 dark:bg-[#20262E] text-slate-800 dark:text-[#F0F3F6] border border-slate-200 dark:border-[#394553]"
                >
                  3D Graph
                </button>
              </div>
            </div>
          ))}
        </div>
      </section>
    </div>
  );
}

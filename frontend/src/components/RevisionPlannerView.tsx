import {
  AlertTriangle,
  ArrowRight,
  BookOpen,
  Calendar,
  CheckCircle2,
  ClipboardCheck,
  Clock,
  History,
  Layers,
  ListChecks,
  RefreshCw,
  Timer,
} from 'lucide-react';
import { useEffect, useMemo, useState } from 'react';
import type { ConceptNode, DashboardMetrics, DifficultyLevel, Subject } from '../types/learning';
import {
  calculateDifficultyWeightedCadence,
  generateConsolidatedDailyPlan,
  generateSmartRevisionPlan,
  type PlannedRevisionSession,
} from '../utils/revisionPlanner';
import type { AppSection } from './TopBar';

interface RevisionPlannerViewProps {
  subjects: Subject[];
  metrics?: DashboardMetrics | null;
  onStartRevisionInTutor: (subjectId: string, conceptId: string) => void;
  onStartPractice: (subjectId: string, conceptId: string) => void;
  onMarkSessionComplete: (subjectId: string, conceptId: string, cadenceDays: number) => void;
  onRescheduleRevision: (subjectId: string, conceptId: string, nextRevisionAt: string, note?: string) => void;
  onApplyAutoScheduleDates?: (
    updates: Array<{ subjectId: string; conceptId: string; nextRevisionAt: string }>
  ) => void;
  onNavigate: (section: AppSection) => void;
}

const URGENCY_LABELS: Record<
  PlannedRevisionSession['urgency'],
  { label: string; textClass: string }
> = {
  gap_blocker: { label: 'Prerequisite Gap Blocker', textClass: 'text-rose-600 dark:text-rose-400' },
  overdue: { label: 'Overdue Task', textClass: 'text-amber-600 dark:text-amber-400' },
  due_today: { label: 'Due Today', textClass: 'text-sky-600 dark:text-sky-400' },
  scheduled: { label: 'Scheduled Review', textClass: 'text-slate-600 dark:text-[#A8B5C4]' },
};

const DIFFICULTY_LABELS: Record<DifficultyLevel, string> = {
  advanced: 'High Difficulty',
  intermediate: 'Intermediate',
  foundational: 'Foundational',
};

function formatCountdown(targetIso?: string | null, nowMs: number = Date.now()): string {
  if (!targetIso) return 'Not scheduled';
  const diffMs = new Date(targetIso).getTime() - nowMs;
  if (Number.isNaN(diffMs)) return 'Scheduled';
  if (diffMs <= 0) return 'Due now';
  const totalSec = Math.floor(diffMs / 1000);
  const days = Math.floor(totalSec / 86400);
  const hours = Math.floor((totalSec % 86400) / 3600);
  const mins = Math.floor((totalSec % 3600) / 60);
  const secs = totalSec % 60;
  if (days > 0) return `${days}d ${hours}h ${mins}m`;
  return `${hours}h ${mins}m ${secs}s`;
}

export function RevisionPlannerView({
  subjects,
  metrics,
  onStartRevisionInTutor,
  onStartPractice,
  onMarkSessionComplete,
  onRescheduleRevision,
  onApplyAutoScheduleDates,
  onNavigate,
}: RevisionPlannerViewProps) {
  const [subjectFilterId, setSubjectFilterId] = useState<string>('ALL');
  const [difficultyFilter, setDifficultyFilter] = useState<'all' | DifficultyLevel>('all');
  const [dailyCapacity, setDailyCapacity] = useState<number>(3);
  const [rescheduleTarget, setRescheduleTarget] = useState<{
    subjectId: string;
    concept: ConceptNode;
  } | null>(null);
  const [rescheduleDate, setRescheduleDate] = useState<string>('');
  const [syncedCount, setSyncedCount] = useState<number>(0);
  const [nowMs, setNowMs] = useState<number>(() => Date.now());

  useEffect(() => {
    const timer = window.setInterval(() => setNowMs(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, []);

  const plan = useMemo(
    () =>
      generateSmartRevisionPlan(subjects, {
        subjectFilterId,
        difficultyFilter,
        dailyCapacity,
        horizonDays: 7,
      }),
    [subjects, subjectFilterId, difficultyFilter, dailyCapacity]
  );

  // Build lookup for Chapter name per concept ID + Subject
  const chapterNameMap = useMemo(() => {
    const map = new Map<string, string>();
    for (const s of subjects) {
      const chapById = new Map(s.chapters.map((ch) => [ch.id, ch.title]));
      for (const c of s.concepts) {
        if (c.chapterId && chapById.has(c.chapterId)) {
          map.set(`${s.id}:${c.id}`, chapById.get(c.chapterId)!);
        } else {
          map.set(`${s.id}:${c.id}`, c.topic || 'Core Chapter');
        }
      }
    }
    return map;
  }, [subjects]);

  const overdueItems = useMemo(
    () =>
      plan.priorityQueue.filter(
        (item) => item.urgency === 'overdue' || item.urgency === 'gap_blocker'
      ),
    [plan]
  );

  const nextTask = plan.priorityQueue[0] ?? null;

  // Combine persisted revision history from DB metrics + concept records
  const revisionHistory = useMemo(() => {
    if (metrics?.revisionHistory && metrics.revisionHistory.length > 0) {
      return metrics.revisionHistory;
    }
    const items: Array<{
      conceptId: string;
      conceptName: string;
      subjectId: string;
      subjectName: string;
      action: string;
      mastery: number;
      nextRevisionAt?: string | null;
      note?: string;
      timestamp: string;
    }> = [];
    for (const s of subjects) {
      for (const c of s.concepts) {
        for (const h of c.revisionHistory ?? []) {
          items.push({
            conceptId: c.id,
            conceptName: c.name,
            subjectId: s.id,
            subjectName: s.name,
            action: h.action,
            mastery: h.mastery,
            nextRevisionAt: h.nextRevisionAt,
            note: h.note,
            timestamp: h.timestamp,
          });
        }
      }
    }
    items.sort((a, b) => b.timestamp.localeCompare(a.timestamp));
    return items;
  }, [metrics?.revisionHistory, subjects]);

  function handleQuickComplete(subjectId: string, concept: ConceptNode) {
    const cadence = calculateDifficultyWeightedCadence(concept);
    onMarkSessionComplete(subjectId, concept.id, cadence);
  }

  function handleRunAutoSchedule() {
    const generated = generateConsolidatedDailyPlan(subjects, {
      maxItems: Math.max(5, dailyCapacity + 3),
    });
    setSyncedCount(generated.nextRevisionUpdates.length);
    if (generated.nextRevisionUpdates.length > 0) {
      onApplyAutoScheduleDates?.(generated.nextRevisionUpdates);
    }
  }

  function openReschedule(subjectId: string, concept: ConceptNode) {
    const base = concept.nextRevisionAt
      ? concept.nextRevisionAt.slice(0, 10)
      : new Date(Date.now() + 2 * 86400000).toISOString().slice(0, 10);
    setRescheduleDate(base);
    setRescheduleTarget({ subjectId, concept });
  }

  function submitReschedule(e: React.FormEvent) {
    e.preventDefault();
    if (!rescheduleTarget || !rescheduleDate) return;
    const iso = `${rescheduleDate}T09:00:00Z`;
    onRescheduleRevision(
      rescheduleTarget.subjectId,
      rescheduleTarget.concept.id,
      iso,
      `Rescheduled to ${rescheduleDate}`
    );
    setRescheduleTarget(null);
  }

  const maxDailyLoad = Math.max(1, ...plan.days.map((d) => d.sessions.length));

  return (
    <div className="space-y-7">
      {/* Header & Controls */}
      <section className="flex flex-col xl:flex-row xl:items-end justify-between gap-5 border-b border-slate-200 dark:border-[#394553] pb-5">
        <div className="max-w-xl">
          <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-500 dark:text-[#A8B5C4] mb-1">
            Performance &amp; Gap-Aware Spaced Repetition
          </p>
          <h1 className="font-display text-2xl sm:text-3xl font-bold text-slate-900 dark:text-[#F0F3F6] tracking-tight">
            Revision Planner
          </h1>
          <p className="text-xs sm:text-sm text-slate-600 dark:text-[#A3ADBA] mt-1.5">
            Calculates intervals from quiz accuracy, mastery, last studied timestamps, and prerequisite gaps across every subject.
          </p>
        </div>

        <div className="flex flex-wrap items-end gap-3 shrink-0">
          <div>
            <label htmlFor="planner-subject-filter" className="block text-[11px] font-medium text-slate-600 dark:text-[#A3ADBA] mb-1">
              Subject
            </label>
            <select
              id="planner-subject-filter"
              value={subjectFilterId}
              onChange={(e) => setSubjectFilterId(e.target.value)}
              className="px-3 py-2 text-xs bg-white dark:bg-[#20262E] border border-slate-300 dark:border-[#394553] text-slate-900 dark:text-[#F0F3F6] rounded-lg"
            >
              <option value="ALL">All Subjects ({subjects.length})</option>
              {subjects.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.name}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label htmlFor="planner-diff-filter" className="block text-[11px] font-medium text-slate-600 dark:text-[#A3ADBA] mb-1">
              Difficulty
            </label>
            <select
              id="planner-diff-filter"
              value={difficultyFilter}
              onChange={(e) => setDifficultyFilter(e.target.value as 'all' | DifficultyLevel)}
              className="px-3 py-2 text-xs bg-white dark:bg-[#20262E] border border-slate-300 dark:border-[#394553] text-slate-900 dark:text-[#F0F3F6] rounded-lg"
            >
              <option value="all">All Levels</option>
              <option value="advanced">High Difficulty</option>
              <option value="intermediate">Intermediate</option>
              <option value="foundational">Foundational</option>
            </select>
          </div>

          <div>
            <label htmlFor="planner-capacity-select" className="block text-[11px] font-medium text-slate-600 dark:text-[#A3ADBA] mb-1">
              Daily Load
            </label>
            <select
              id="planner-capacity-select"
              value={dailyCapacity}
              onChange={(e) => setDailyCapacity(Number(e.target.value))}
              className="px-3 py-2 text-xs bg-white dark:bg-[#20262E] border border-slate-300 dark:border-[#394553] text-slate-900 dark:text-[#F0F3F6] rounded-lg"
            >
              <option value={2}>2 concepts/day</option>
              <option value={3}>3 concepts/day</option>
              <option value={4}>4 concepts/day</option>
              <option value={5}>5 concepts/day</option>
            </select>
          </div>

          <button
            type="button"
            onClick={handleRunAutoSchedule}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg text-xs font-semibold bg-slate-900 hover:bg-slate-800 dark:bg-[#536273] dark:hover:bg-[#627386] text-white"
          >
            <RefreshCw className="w-3.5 h-3.5" />
            <span>Sync Auto-Schedule</span>
          </button>
        </div>
      </section>

      {syncedCount > 0 && (
        <div className="cb-steel-card rounded-xl px-4 py-3 text-xs text-emerald-700 dark:text-emerald-300 flex items-center gap-2">
          <CheckCircle2 className="w-4 h-4 shrink-0" />
          <span>Synced {syncedCount} optimal revision date(s) to your SQLite study schedule.</span>
        </div>
      )}

      {/* Summary Bar + Live Countdown */}
      <section className="grid grid-cols-1 md:grid-cols-4 gap-4">
        <div className="cb-steel-card rounded-xl p-4 space-y-1">
          <div className="flex items-center justify-between text-xs text-slate-500 dark:text-[#A3ADBA]">
            <span>Next Revision Countdown</span>
            <Timer className="w-4 h-4 text-[#A8B5C4]" />
          </div>
          <div className="font-mono text-xl font-bold text-slate-900 dark:text-[#F0F3F6]">
            {nextTask
              ? formatCountdown(nextTask.concept.nextRevisionAt ?? new Date().toISOString(), nowMs)
              : 'Up to date'}
          </div>
          <div className="text-[11px] text-slate-500 dark:text-[#A3ADBA] truncate">
            {nextTask
              ? `${nextTask.concept.name} (${nextTask.concept.nextRevisionAt?.slice(0, 10) || 'Today'})`
              : 'No pending concept due'}
          </div>
        </div>

        <div className="cb-steel-card rounded-xl p-4 space-y-1">
          <div className="flex items-center justify-between text-xs text-slate-500 dark:text-[#A3ADBA]">
            <span>Overdue &amp; Blockers</span>
            <AlertTriangle className="w-4 h-4 text-amber-500" />
          </div>
          <div className="font-display text-2xl font-bold text-amber-600 dark:text-amber-400 tabular-nums">
            {overdueItems.length}
          </div>
          <div className="text-[11px] text-slate-500 dark:text-[#A3ADBA]">
            Immediate attention recommended
          </div>
        </div>

        <div className="cb-steel-card rounded-xl p-4 space-y-1">
          <div className="flex items-center justify-between text-xs text-slate-500 dark:text-[#A3ADBA]">
            <span>7-Day Planned Load</span>
            <Calendar className="w-4 h-4 text-[#A8B5C4]" />
          </div>
          <div className="font-display text-2xl font-bold text-slate-900 dark:text-[#F0F3F6] tabular-nums">
            {plan.metrics.totalWeeklySessions}
          </div>
          <div className="text-[11px] text-slate-500 dark:text-[#A3ADBA]">
            Avg intervals: {plan.metrics.avgCadenceByDifficulty.advanced}d adv · {plan.metrics.avgCadenceByDifficulty.foundational}d base
          </div>
        </div>

        <div className="cb-steel-card rounded-xl p-4 space-y-1">
          <div className="flex items-center justify-between text-xs text-slate-500 dark:text-[#A3ADBA]">
            <span>Daily Workload Cap</span>
            <ListChecks className="w-4 h-4 text-emerald-500" />
          </div>
          <div className="font-display text-2xl font-bold text-slate-900 dark:text-[#F0F3F6] tabular-nums">
            {dailyCapacity} / day
          </div>
          <div className="text-[11px] text-slate-500 dark:text-[#A3ADBA]">
            Due today: {plan.metrics.dueTodayCount} concept(s)
          </div>
        </div>
      </section>

      {/* Overdue & Concepts Due List (with Mark Complete, Reschedule, Study, Practice) */}
      <section className="cb-steel-card rounded-2xl p-6 space-y-4">
        <div className="flex items-center justify-between">
          <div>
            <h2 className="font-display text-base font-semibold text-slate-900 dark:text-[#F0F3F6]">
              Concepts Due &amp; Priority Queue
            </h2>
            <p className="text-xs text-slate-500 dark:text-[#A3ADBA]">
              Includes Subject, Chapter, Priority, Next Date, and quick actions.
            </p>
          </div>
          <span className="text-xs font-mono text-slate-500 dark:text-[#A8B5C4]">
            {plan.priorityQueue.length} concepts
          </span>
        </div>

        {plan.priorityQueue.length === 0 ? (
          <div className="py-8 text-center text-xs text-slate-500 dark:text-[#A3ADBA]">
            No concepts match the selected filters. Upload materials or select All Subjects.
          </div>
        ) : (
          <div className="space-y-3">
            {plan.priorityQueue.slice(0, 12).map((item) => {
              const urg = URGENCY_LABELS[item.urgency];
              const chapTitle = chapterNameMap.get(`${item.subjectId}:${item.concept.id}`) || 'Core Chapter';
              const nextDateStr = item.concept.nextRevisionAt
                ? item.concept.nextRevisionAt.slice(0, 10)
                : 'Today';
              const statusLabel =
                item.concept.status === 'mastered'
                  ? 'Mastered'
                  : item.concept.status === 'needs_revision'
                    ? 'Needs Revision'
                    : item.concept.status === 'in_progress'
                      ? 'Learning'
                      : 'Not Started';
              return (
                <div
                  key={`${item.subjectId}-${item.concept.id}`}
                  data-testid={`revision-item-${item.concept.id}`}
                  className="p-4 rounded-xl bg-slate-50 dark:bg-[#20262E] border border-slate-200 dark:border-[#394553] flex flex-col lg:flex-row lg:items-center justify-between gap-4"
                >
                  <div className="space-y-1 min-w-0">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-display text-sm font-bold text-slate-900 dark:text-[#F0F3F6]">
                        {item.concept.name}
                      </span>
                      <span className={`text-[11px] font-semibold ${urg.textClass}`}>
                        {urg.label}
                      </span>
                      <span className="px-2 py-0.5 rounded text-[10px] font-mono bg-slate-200 dark:bg-[#252D37] text-slate-700 dark:text-[#A8B5C4]">
                        {DIFFICULTY_LABELS[item.concept.difficulty]}
                      </span>
                      <span className="px-2 py-0.5 rounded text-[10px] font-mono bg-slate-200 dark:bg-[#252D37] text-slate-700 dark:text-[#F0F3F6]">
                        {statusLabel} · {item.concept.mastery}%
                      </span>
                    </div>
                    <div className="text-xs text-slate-600 dark:text-[#A3ADBA] flex flex-wrap gap-x-2 gap-y-0.5">
                      <span className="font-medium text-slate-800 dark:text-[#F0F3F6]">{item.subjectName}</span>
                      <span>·</span>
                      <span>Chapter: {chapTitle}</span>
                      <span>·</span>
                      <span className="font-mono">Next: {nextDateStr}</span>
                      <span>·</span>
                      <span>Interval: {item.cadenceDays}d</span>
                    </div>
                    <p className="text-[11px] text-slate-500 dark:text-[#8E9BAA]">{item.reason}</p>
                  </div>

                  <div className="flex flex-wrap items-center gap-2 shrink-0">
                    <button
                      type="button"
                      onClick={() => handleQuickComplete(item.subjectId, item.concept)}
                      className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg text-xs font-semibold bg-emerald-600 hover:bg-emerald-500 text-white"
                    >
                      <CheckCircle2 className="w-3.5 h-3.5" />
                      <span>Complete</span>
                    </button>
                    <button
                      type="button"
                      onClick={() => openReschedule(item.subjectId, item.concept)}
                      className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg text-xs font-medium bg-white dark:bg-[#171B21] border border-slate-300 dark:border-[#394553] text-slate-700 dark:text-[#A8B5C4]"
                    >
                      <Clock className="w-3.5 h-3.5" />
                      <span>Reschedule</span>
                    </button>
                    <button
                      type="button"
                      onClick={() => onStartPractice(item.subjectId, item.concept.id)}
                      className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg text-xs font-medium bg-white dark:bg-[#171B21] border border-slate-300 dark:border-[#394553] text-slate-700 dark:text-[#A8B5C4]"
                    >
                      <ClipboardCheck className="w-3.5 h-3.5" />
                      <span>Practice</span>
                    </button>
                    <button
                      type="button"
                      onClick={() => onStartRevisionInTutor(item.subjectId, item.concept.id)}
                      className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg text-xs font-semibold bg-slate-900 dark:bg-[#536273] text-white"
                    >
                      <BookOpen className="w-3.5 h-3.5" />
                      <span>Open Concept</span>
                      <ArrowRight className="w-3 h-3" />
                    </button>
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </section>

      {/* Reschedule Modal */}
      {rescheduleTarget && (
        <div
          role="dialog"
          aria-modal="true"
          className="fixed inset-0 z-50 flex items-center justify-center bg-[#0d1014]/75 p-4"
        >
          <form onSubmit={submitReschedule} className="cb-steel-card w-full max-w-sm rounded-2xl p-6 space-y-4">
            <h3 className="font-display text-base font-semibold text-slate-900 dark:text-[#F0F3F6]">
              Reschedule Revision
            </h3>
            <p className="text-xs text-slate-600 dark:text-[#A3ADBA]">
              Choose a new target revision date for <strong>{rescheduleTarget.concept.name}</strong>.
            </p>
            <input
              type="date"
              value={rescheduleDate}
              onChange={(e) => setRescheduleDate(e.target.value)}
              required
              className="w-full px-3 py-2 text-sm rounded-lg bg-slate-50 dark:bg-[#171B21] border border-slate-300 dark:border-[#394553] text-slate-900 dark:text-[#F0F3F6]"
            />
            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setRescheduleTarget(null)}
                className="px-3 py-1.5 text-xs rounded-lg border border-slate-300 dark:border-[#394553] text-slate-600 dark:text-[#A3ADBA]"
              >
                Cancel
              </button>
              <button
                type="submit"
                className="px-4 py-1.5 text-xs font-semibold rounded-lg bg-slate-900 dark:bg-[#536273] text-white"
              >
                Save Date
              </button>
            </div>
          </form>
        </div>
      )}

      {/* 7-Day Schedule & Daily Revision Workload */}
      <section className="cb-steel-card rounded-2xl p-6 space-y-4">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2">
            <Layers className="w-4 h-4 text-[#A8B5C4]" />
            <h2 className="font-display text-base font-semibold text-slate-900 dark:text-[#F0F3F6]">
              Upcoming 7-Day Revision Schedule &amp; Daily Workload
            </h2>
          </div>
          <button
            type="button"
            onClick={() => onNavigate('study')}
            className="text-xs text-slate-600 dark:text-[#A8B5C4] hover:underline"
          >
            Go to Study Workspace →
          </button>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-7 gap-3">
          {plan.days.map((day) => {
            const loadPct = Math.round((day.sessions.length / maxDailyLoad) * 100);
            return (
              <div
                key={day.dayIndex}
                className="rounded-xl bg-slate-50 dark:bg-[#20262E] border border-slate-200 dark:border-[#394553] p-3 flex flex-col justify-between gap-2.5"
              >
                <div>
                  <div className="flex items-center justify-between">
                    <span className="text-xs font-bold text-slate-900 dark:text-[#F0F3F6]">
                      {day.dayLabel}
                    </span>
                    <span className="text-[10px] font-mono text-slate-500 dark:text-[#A3ADBA]">
                      {day.dateLabel}
                    </span>
                  </div>
                  <div className="h-1.5 w-full rounded-full bg-slate-200 dark:bg-[#171B21] mt-2 overflow-hidden">
                    <div
                      className="h-full rounded-full bg-slate-700 dark:bg-[#A8B5C4]"
                      style={{ width: `${Math.max(8, loadPct)}%` }}
                    />
                  </div>
                  <div className="text-[10px] text-slate-500 dark:text-[#A3ADBA] mt-1">
                    {day.sessions.length} task(s)
                  </div>
                </div>

                <div className="space-y-1.5">
                  {day.sessions.length === 0 ? (
                    <div className="text-[11px] text-slate-400 dark:text-[#7D8B99] py-2">
                      Light day
                    </div>
                  ) : (
                    day.sessions.map((s) => (
                      <button
                        key={s.id}
                        type="button"
                        onClick={() => onStartRevisionInTutor(s.subjectId, s.concept.id)}
                        className="w-full text-left p-2 rounded-lg bg-white dark:bg-[#252D37] border border-slate-200 dark:border-[#394553] hover:border-slate-400 dark:hover:border-[#536273]"
                      >
                        <div className="text-[11px] font-semibold text-slate-900 dark:text-[#F0F3F6] truncate">
                          {s.concept.name}
                        </div>
                        <div className="text-[10px] text-slate-500 dark:text-[#A3ADBA] truncate">
                          {s.subjectName}
                        </div>
                      </button>
                    ))
                  )}
                </div>
              </div>
            );
          })}
        </div>
      </section>

      {/* Persisted Revision History */}
      <section className="cb-steel-card rounded-2xl p-6 space-y-4">
        <div className="flex items-center gap-2">
          <History className="w-4 h-4 text-[#A8B5C4]" />
          <h2 className="font-display text-base font-semibold text-slate-900 dark:text-[#F0F3F6]">
            Revision History
          </h2>
        </div>

        {revisionHistory.length === 0 ? (
          <p className="text-xs text-slate-500 dark:text-[#A3ADBA]">
            Complete or reschedule any concept revision above to see persisted SQLite revision history.
          </p>
        ) : (
          <div className="space-y-2 max-h-64 overflow-y-auto pr-1">
            {revisionHistory.slice(0, 15).map((entry, idx) => (
              <div
                key={`${entry.conceptId}-${entry.timestamp}-${idx}`}
                className="flex flex-wrap items-center justify-between gap-2 p-3 rounded-xl bg-slate-50 dark:bg-[#20262E] border border-slate-200 dark:border-[#394553] text-xs"
              >
                <div>
                  <span className="font-semibold text-slate-900 dark:text-[#F0F3F6]">
                    {entry.conceptName}
                  </span>{' '}
                  <span className="text-slate-500 dark:text-[#A3ADBA]">
                    ({entry.subjectName}) · <span className="capitalize">{entry.action}</span> · Mastery {entry.mastery}%
                  </span>
                  {entry.note && (
                    <span className="ml-2 text-slate-500 dark:text-[#8E9BAA]">— {entry.note}</span>
                  )}
                </div>
                <span className="font-mono text-[11px] text-slate-500 dark:text-[#8E9BAA]">
                  {entry.timestamp.slice(0, 16).replace('T', ' ')}
                </span>
              </div>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}

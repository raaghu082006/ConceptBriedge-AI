import { useState } from 'react';
import type { DashboardMetrics, Subject } from '../types/learning';
import type { ThemeMode } from '../utils/uiPreferences';
import { SubjectAnalyticsSubDashboard } from './SubjectAnalyticsSubDashboard';
import type { AppSection } from './TopBar';

interface AnalyticsViewProps {
  subjects: Subject[];
  metrics: DashboardMetrics | null;
  theme: ThemeMode;
  onSelectSubject: (
    subjectId: string,
    destination: AppSection,
    subTab?: string,
    conceptId?: string
  ) => void;
}

export function AnalyticsView({
  subjects,
  metrics,
  theme,
  onSelectSubject,
}: AnalyticsViewProps) {
  const [selectedSubjectId, setSelectedSubjectId] = useState<string>('ALL');

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-end justify-between gap-4 border-b border-slate-200 dark:border-[#394553] pb-5">
        <div>
          <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-500 dark:text-[#A8B5C4]">
            Deterministic Concept Performance &amp; Retention Telemetry
          </p>
          <h1 className="font-display text-2xl sm:text-3xl font-bold text-slate-900 dark:text-[#F0F3F6] mt-0.5">
            Learning Analytics
          </h1>
        </div>

        <select
          aria-label="Filter analytics by subject"
          value={selectedSubjectId}
          onChange={(e) => setSelectedSubjectId(e.target.value)}
          className="px-3 py-2 text-xs sm:text-sm bg-white dark:bg-[#20262E] border border-slate-300 dark:border-[#394553] text-slate-900 dark:text-[#F0F3F6] rounded-xl"
        >
          <option value="ALL">All Subjects ({subjects.length})</option>
          {subjects.map((s) => (
            <option key={s.id} value={s.id}>
              {s.name}
            </option>
          ))}
        </select>
      </div>

      {metrics && (
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-4">
          <div className="cb-steel-card rounded-xl p-4">
            <div className="text-xs text-slate-500 dark:text-[#A3ADBA]">Study Streak</div>
            <div className="font-display text-2xl font-bold text-slate-900 dark:text-[#F0F3F6] mt-1">
              {metrics.studyStreakDays} days
            </div>
          </div>
          <div className="cb-steel-card rounded-xl p-4">
            <div className="text-xs text-slate-500 dark:text-[#A3ADBA]">Total Learning Time</div>
            <div className="font-display text-2xl font-bold text-slate-900 dark:text-[#F0F3F6] mt-1">
              {metrics.learningMinutesTotal} min
            </div>
          </div>
          <div className="cb-steel-card rounded-xl p-4">
            <div className="text-xs text-slate-500 dark:text-[#A3ADBA]">Today&apos;s Activity</div>
            <div className="font-display text-2xl font-bold text-emerald-600 dark:text-emerald-400 mt-1">
              {metrics.todayActionsCount} action(s)
            </div>
          </div>
          <div className="cb-steel-card rounded-xl p-4">
            <div className="text-xs text-slate-500 dark:text-[#A3ADBA]">Logged Revision Events</div>
            <div className="font-display text-2xl font-bold text-slate-900 dark:text-[#F0F3F6] mt-1">
              {metrics.revisionHistory.length}
            </div>
          </div>
        </div>
      )}

      <SubjectAnalyticsSubDashboard
        subjects={subjects}
        selectedSubjectId={selectedSubjectId}
        theme={theme}
        onSelectSubjectFilter={setSelectedSubjectId}
        onSelectSubject={onSelectSubject}
      />
    </div>
  );
}

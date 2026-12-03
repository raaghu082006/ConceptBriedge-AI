import {
  AlertTriangle,
  ArrowRight,
  Atom,
  BookOpen,
  Compass,
  Cpu,
  Dna,
  FlaskConical,
  GitBranch,
  Landmark,
  LineChart,
  Sigma,
} from 'lucide-react';
import { useRef, useState } from 'react';
import type { ConceptGap, Subject, SubjectSummaryMetrics } from '../types/learning';
import { getSubjectVisualTheme, type SubjectMotif } from '../utils/uiPreferences';
import type { AppSection } from './TopBar';

interface TiltSubjectCardProps {
  subject: Subject;
  metrics: SubjectSummaryMetrics;
  topGap?: ConceptGap;
  reducedMotion: boolean;
  onSelectSubject: (
    subjectId: string,
    destination: AppSection,
    subTab?: string,
    conceptId?: string
  ) => void;
}

const MOTIF_ICONS: Record<SubjectMotif, typeof Sigma> = {
  math: Sigma,
  physics: Atom,
  biology: Dna,
  chemistry: FlaskConical,
  computing: Cpu,
  commerce: LineChart,
  humanities: Landmark,
  general: Compass,
};

export function TiltSubjectCard({
  subject,
  metrics,
  topGap,
  reducedMotion,
  onSelectSubject,
}: TiltSubjectCardProps) {
  const cardRef = useRef<HTMLElement>(null);
  const [tilt, setTilt] = useState({ rx: 0, ry: 0, glowX: 50, glowY: 50, active: false });

  const visual = getSubjectVisualTheme(subject.name, subject.category);
  const MotifIcon = MOTIF_ICONS[visual.motif];

  function handleMouseMove(e: React.MouseEvent<HTMLElement>) {
    if (reducedMotion || !cardRef.current) return;
    const rect = cardRef.current.getBoundingClientRect();
    if (!rect.width || !rect.height) return;
    const px = (e.clientX - rect.left) / rect.width;
    const py = (e.clientY - rect.top) / rect.height;
    const ry = (px - 0.5) * 7.5;
    const rx = -(py - 0.5) * 7.5;
    setTilt({ rx, ry, glowX: px * 100, glowY: py * 100, active: true });
  }

  function handleMouseLeave() {
    setTilt({ rx: 0, ry: 0, glowX: 50, glowY: 50, active: false });
  }

  return (
    <article
      ref={cardRef}
      data-testid={`subject-card-${subject.id}`}
      onMouseMove={handleMouseMove}
      onMouseLeave={handleMouseLeave}
      style={{
        transform: reducedMotion
          ? undefined
          : `perspective(960px) rotateX(${tilt.rx}deg) rotateY(${tilt.ry}deg) translateZ(${tilt.active ? 4 : 0}px)`,
        transition: tilt.active
          ? 'transform 90ms ease-out, box-shadow 180ms ease-out'
          : 'transform 260ms ease-out, box-shadow 260ms ease-out',
      }}
      className="relative overflow-hidden rounded-2xl border border-slate-200/90 dark:border-[#394553] bg-white/95 dark:bg-[#252D37]/95 p-5 flex flex-col justify-between gap-4 shadow-sm hover:shadow-xl"
    >
      {/* Subtle subject discipline backdrop gradient & motif emblem */}
      <div
        aria-hidden="true"
        className={`pointer-events-none absolute inset-0 bg-gradient-to-br ${visual.gradientClass} opacity-55 dark:opacity-75`}
      />
      {tilt.active && !reducedMotion && (
        <div
          aria-hidden="true"
          className="pointer-events-none absolute inset-0"
          style={{
            background: `radial-gradient(240px circle at ${tilt.glowX}% ${tilt.glowY}%, rgba(168,181,196,0.12), transparent 70%)`,
          }}
        />
      )}

      <div className="relative space-y-3">
        <div className="flex items-start justify-between gap-4">
          <div className="flex items-start gap-3 min-w-0">
            <div
              className="w-10 h-10 rounded-xl flex items-center justify-center shrink-0 border border-slate-200/80 dark:border-[#394553] bg-white/90 dark:bg-[#20262E] shadow-xs"
              style={{ color: visual.accentHex }}
              aria-hidden="true"
            >
              <MotifIcon className="w-5 h-5" />
            </div>

            <div className="min-w-0">
              <div className="flex flex-wrap items-center gap-1.5 text-xs text-slate-500 dark:text-[#A3ADBA]">
                <span>{subject.category}</span>
                <span aria-hidden="true">·</span>
                <span>{subject.level}</span>
                <span aria-hidden="true">·</span>
                <span className="tabular-nums">{subject.chapters.length} chapters</span>
              </div>
              <h3 className="font-display text-lg font-semibold text-slate-950 dark:text-[#F0F3F6] mt-0.5 truncate">
                {subject.name}
              </h3>
            </div>
          </div>

          <div className="text-right shrink-0">
            <div className="font-display text-xl font-bold text-slate-950 dark:text-[#F0F3F6] tabular-nums">
              {metrics.progressPercent}%
            </div>
            <div className="text-[11px] text-slate-500 dark:text-[#A3ADBA]">Progress</div>
          </div>
        </div>

        {/* Steel progress bar */}
        <div
          className="w-full h-2 bg-slate-200/80 dark:bg-[#171B21] rounded-full overflow-hidden"
          role="progressbar"
          aria-valuenow={metrics.progressPercent}
          aria-valuemin={0}
          aria-valuemax={100}
          aria-label={`${subject.name} progress`}
        >
          <div
            className="h-full rounded-full transition-all duration-300 bg-gradient-to-r from-[#536273] to-[#A8B5C4]"
            style={{ width: `${metrics.progressPercent}%` }}
          />
        </div>

        {/* Core Metrics Row */}
        <div className="grid grid-cols-3 gap-3 pt-1 text-xs">
          <div className="border-t border-slate-200/70 dark:border-slate-700/60 pt-2.5">
            <div className="text-slate-500 dark:text-slate-400">Mastered</div>
            <div className="font-semibold text-emerald-700 dark:text-emerald-400 text-sm mt-0.5 tabular-nums">
              {metrics.masteredCount} / {subject.concepts.length}
            </div>
          </div>
          <div className="border-t border-slate-200/70 dark:border-slate-700/60 pt-2.5">
            <div className="text-slate-500 dark:text-slate-400">Needs Revision</div>
            <div className="font-semibold text-amber-700 dark:text-amber-400 text-sm mt-0.5 tabular-nums">
              {metrics.revisionCount}
            </div>
          </div>
          <div className="border-t border-slate-200/70 dark:border-slate-700/60 pt-2.5">
            <div className="text-slate-500 dark:text-slate-400">Recent Assessment</div>
            <div className="font-semibold text-slate-900 dark:text-slate-100 text-sm mt-0.5 tabular-nums truncate">
              {metrics.latestAssessment
                ? `${metrics.latestAssessment.scorePercent}%`
                : 'Not taken'}
            </div>
          </div>
        </div>

        {/* Gap warning or Next Recommended Activity */}
        {topGap ? (
          <div className="bg-amber-50/90 dark:bg-amber-950/45 border border-amber-200 dark:border-amber-500/40 rounded-xl px-3.5 py-2.5 text-xs text-amber-950 dark:text-amber-100 flex items-start gap-2">
            <AlertTriangle
              className="w-4 h-4 text-amber-700 dark:text-amber-400 shrink-0 mt-0.5"
              aria-hidden="true"
            />
            <div>
              <span className="font-semibold">Concept Gap: </span>
              <span>{topGap.reason}</span>
            </div>
          </div>
        ) : (
          <div className="bg-slate-50/90 dark:bg-[#20262E] border border-slate-200/80 dark:border-[#394553] rounded-xl px-3.5 py-2.5 text-xs text-slate-700 dark:text-[#A3ADBA]">
            <span className="font-semibold text-slate-900 dark:text-[#F0F3F6]">Next recommended: </span>
            <span>{metrics.nextRecommendedActivity.label}</span>
          </div>
        )}
      </div>

      {/* Card Actions */}
      <div className="relative flex flex-wrap items-center justify-between gap-2 pt-3 border-t border-slate-200/70 dark:border-[#394553]">
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => onSelectSubject(subject.id, 'graph')}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium text-slate-700 dark:text-[#F0F3F6] bg-white dark:bg-[#20262E] border border-slate-200 dark:border-[#394553] rounded-lg hover:border-slate-400 dark:hover:border-[#A8B5C4] whitespace-nowrap transition-colors"
          >
            <GitBranch className="w-3.5 h-3.5" aria-hidden="true" />
            <span>Knowledge Graph</span>
          </button>
          <button
            type="button"
            onClick={() => onSelectSubject(subject.id, 'study', 'assessments')}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium text-slate-700 dark:text-[#F0F3F6] bg-white dark:bg-[#20262E] border border-slate-200 dark:border-[#394553] rounded-lg hover:border-slate-400 dark:hover:border-[#A8B5C4] whitespace-nowrap transition-colors"
          >
            <BookOpen className="w-3.5 h-3.5" aria-hidden="true" />
            <span>Assessments</span>
          </button>
        </div>

        <button
          type="button"
          onClick={() => {
            const actionType = metrics.nextRecommendedActivity.actionType;
            if (actionType === 'upload') {
              onSelectSubject(subject.id, 'upload');
            } else if (actionType === 'assessment') {
              onSelectSubject(subject.id, 'study', 'assessments');
            } else {
              onSelectSubject(subject.id, 'study', 'tutor');
            }
          }}
          className="inline-flex items-center gap-1.5 px-3.5 py-1.5 text-xs font-semibold text-white dark:text-[#171B21] bg-slate-900 hover:bg-slate-800 dark:bg-[#A8B5C4] dark:hover:bg-[#F0F3F6] rounded-lg shadow-xs whitespace-nowrap transition-all"
        >
          <span>
            {metrics.nextRecommendedActivity.actionType === 'upload'
              ? 'Add Material'
              : 'Continue Learning'}
          </span>
          <ArrowRight className="w-3.5 h-3.5" aria-hidden="true" />
        </button>
      </div>
    </article>
  );
}

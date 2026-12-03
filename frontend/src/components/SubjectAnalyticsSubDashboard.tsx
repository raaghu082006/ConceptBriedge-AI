import {
  ArrowRight,
  BarChart3,
  BookOpen,
  CalendarClock,
  CheckCircle2,
  ClipboardCheck,
  Clock,
  Grid3X3,
  Info,
  TrendingUp,
} from 'lucide-react';
import { useMemo, useState } from 'react';
import type { ConceptNode, Subject } from '../types/learning';
import {
  buildRevisionTrendData,
  buildSubjectProgressData,
} from '../utils/dashboardCharts';
import type { ThemeMode } from '../utils/uiPreferences';
import type { AppSection } from './TopBar';

interface SubjectAnalyticsSubDashboardProps {
  subjects: Subject[];
  selectedSubjectId: string;
  theme?: ThemeMode;
  onSelectSubjectFilter?: (subjectId: string) => void;
  onSelectSubject: (
    subjectId: string,
    destination: AppSection,
    subTab?: string,
    conceptId?: string
  ) => void;
}

type MasteryBucket = 'strong' | 'good' | 'practice' | 'weak' | 'unstudied';
type HeatmapFilter = 'all' | 'strong' | 'practice' | 'weak' | 'unstudied';

interface ConceptTileData {
  subjectId: string;
  subjectName: string;
  chapterName: string;
  concept: ConceptNode;
  bucket: MasteryBucket;
  isMeasured: boolean;
  quizAttemptsCount: number;
  latestQuizScore: number | null;
  lastStudiedLabel: string;
  nextRevisionLabel: string;
  suggestedAction: string;
  recommendedPractice: string;
}

function classifyConceptBucket(concept: ConceptNode): {
  bucket: MasteryBucket;
  isMeasured: boolean;
} {
  const unstudied =
    concept.status === 'not_started' &&
    concept.practiceCount === 0 &&
    !concept.lastReviewedAt;
  if (unstudied) {
    return { bucket: 'unstudied', isMeasured: false };
  }
  if (concept.mastery >= 85) return { bucket: 'strong', isMeasured: true };
  if (concept.mastery >= 70) return { bucket: 'good', isMeasured: true };
  if (concept.mastery >= 50) return { bucket: 'practice', isMeasured: true };
  return { bucket: 'weak', isMeasured: true };
}

const BUCKET_STYLES: Record<
  MasteryBucket,
  {
    label: string;
    cardClass: string;
    badgeClass: string;
    dotClass: string;
    description: string;
  }
> = {
  strong: {
    label: 'Strong understanding',
    cardClass:
      'bg-emerald-50/80 dark:bg-emerald-950/30 border-emerald-300 dark:border-emerald-500/40 hover:border-emerald-500',
    badgeClass:
      'bg-emerald-600/15 text-emerald-800 dark:text-emerald-300 border border-emerald-500/35',
    dotClass: 'bg-emerald-500',
    description: '85–100% · Strong understanding',
  },
  good: {
    label: 'Good understanding',
    cardClass:
      'bg-sky-50/75 dark:bg-slate-800/75 border-sky-300/80 dark:border-sky-500/40 hover:border-sky-400',
    badgeClass:
      'bg-sky-600/15 text-sky-800 dark:text-sky-300 border border-sky-500/35',
    dotClass: 'bg-sky-500',
    description: '70–84% · Good understanding',
  },
  practice: {
    label: 'Needs practice',
    cardClass:
      'bg-amber-50/80 dark:bg-amber-950/25 border-amber-300 dark:border-amber-500/40 hover:border-amber-400',
    badgeClass:
      'bg-amber-500/15 text-amber-800 dark:text-amber-300 border border-amber-500/35',
    dotClass: 'bg-amber-500',
    description: '50–69% · Needs practice',
  },
  weak: {
    label: 'Weak concept; revise soon',
    cardClass:
      'bg-rose-50/85 dark:bg-rose-950/30 border-rose-300 dark:border-rose-500/45 hover:border-rose-400',
    badgeClass:
      'bg-rose-600/15 text-rose-800 dark:text-rose-300 border border-rose-500/35',
    dotClass: 'bg-rose-500',
    description: 'Below 50% · Weak concept; revise soon',
  },
  unstudied: {
    label: 'Not studied yet',
    cardClass:
      'bg-slate-100/80 dark:bg-[#20262E] border-slate-300 dark:border-[#394553] hover:border-[#536273]',
    badgeClass:
      'bg-slate-500/15 text-slate-700 dark:text-[#A3ADBA] border border-slate-400/35',
    dotClass: 'bg-slate-400',
    description: 'Not studied yet / insufficient data',
  },
};

function formatShortDate(iso?: string | null): string {
  if (!iso) return 'Not scheduled';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return String(iso).slice(0, 10);
  return d.toLocaleDateString('en-IN', { month: 'short', day: 'numeric', year: 'numeric' });
}

type TimelineGroupKey =
  | 'overdue'
  | 'due_today'
  | 'due_tomorrow'
  | 'due_2_3'
  | 'due_4_7'
  | 'upcoming';

function getTimelineBucket(daysToNextRevision: number): TimelineGroupKey {
  if (daysToNextRevision < 0) return 'overdue';
  if (daysToNextRevision === 0) return 'due_today';
  if (daysToNextRevision === 1) return 'due_tomorrow';
  if (daysToNextRevision <= 3) return 'due_2_3';
  if (daysToNextRevision <= 7) return 'due_4_7';
  return 'upcoming';
}

const TIMELINE_LABELS: Record<
  TimelineGroupKey,
  { title: string; pillClass: string }
> = {
  overdue: {
    title: 'Overdue concepts',
    pillClass: 'bg-rose-500/15 text-rose-700 dark:text-rose-300 border-rose-500/35',
  },
  due_today: {
    title: 'Due today',
    pillClass: 'bg-amber-500/15 text-amber-800 dark:text-amber-300 border-amber-500/35',
  },
  due_tomorrow: {
    title: 'Due tomorrow',
    pillClass: 'bg-[#55C7B0]/15 text-[#0F9D85] dark:text-[#55C7B0] border-[#55C7B0]/35',
  },
  due_2_3: {
    title: 'Due in 2–3 days',
    pillClass: 'bg-sky-500/15 text-sky-700 dark:text-sky-300 border-sky-500/35',
  },
  due_4_7: {
    title: 'Due in 4–7 days',
    pillClass: 'bg-slate-500/15 text-slate-700 dark:text-[#A8B5C4] border-[#536273]/40',
  },
  upcoming: {
    title: 'Upcoming revision',
    pillClass: 'bg-emerald-500/15 text-emerald-700 dark:text-emerald-300 border-emerald-500/35',
  },
};

export function SubjectAnalyticsSubDashboard({
  subjects,
  selectedSubjectId,
  theme = 'dark',
  onSelectSubjectFilter,
  onSelectSubject,
}: SubjectAnalyticsSubDashboardProps) {
  const isDark = theme === 'dark';
  const [heatmapFilter, setHeatmapFilter] = useState<HeatmapFilter>('all');
  const [selectedTileKey, setSelectedTileKey] = useState<string | null>(null);
  const [trendMode, setTrendMode] = useState<'trajectory' | 'forecast'>('trajectory');
  const [hoveredBucketDay, setHoveredBucketDay] = useState<number | null>(null);

  const scopedSubjects = useMemo(() => {
    if (selectedSubjectId === 'ALL') return subjects;
    return subjects.filter((s) => s.id === selectedSubjectId);
  }, [subjects, selectedSubjectId]);

  const progressData = useMemo(() => buildSubjectProgressData(scopedSubjects), [scopedSubjects]);
  const trendData = useMemo(() => buildRevisionTrendData(scopedSubjects), [scopedSubjects]);

  // Build readable concept tiles grouped cleanly with real quiz perf & dates
  const allTiles = useMemo<ConceptTileData[]>(() => {
    const out: ConceptTileData[] = [];
    for (const s of scopedSubjects) {
      const chapMap = new Map(s.chapters.map((ch) => [ch.id, ch.title]));
      for (const c of s.concepts) {
        const { bucket, isMeasured } = classifyConceptBucket(c);
        const chapterName =
          c.chapterId && chapMap.has(c.chapterId) ? chapMap.get(c.chapterId)! : c.topic || 'Core Concepts';

        // Compute related quiz performance strictly from completed assessments
        let quizQs = 0;
        let quizCorrect = 0;
        for (const ass of s.assessments) {
          for (const q of ass.questions) {
            if (q.conceptId === c.id && typeof q.selectedIndex === 'number') {
              quizQs += 1;
              if (q.selectedIndex === q.correctIndex) quizCorrect += 1;
            }
          }
        }
        const latestQuizScore = quizQs > 0 ? Math.round((quizCorrect / quizQs) * 100) : null;

        let suggestedAction = 'Review concepts in Study Workspace';
        let recommendedPractice = 'Start with reading definitions and worked examples, then run a 3-question check.';
        if (bucket === 'strong') {
          suggestedAction = 'Keep strong with periodic recall';
          recommendedPractice = 'Your mastery is strong. Schedule a light mixed review closer to exams.';
        } else if (bucket === 'good') {
          suggestedAction = 'Push to 85%+ with timed quiz';
          recommendedPractice = 'Attempt a medium-difficulty Practice Zone quiz to solidify edge cases.';
        } else if (bucket === 'practice') {
          suggestedAction = 'Practice weak subtopics today';
          recommendedPractice = 'Review step-by-step examples in Study Workspace, then run a 4-question concept drill.';
        } else if (bucket === 'weak') {
          suggestedAction = 'Revise urgently before moving on';
          recommendedPractice = 'Open AI Tutor for an adaptive explanation in your language and retake practice MCQs.';
        }

        out.push({
          subjectId: s.id,
          subjectName: s.name,
          chapterName,
          concept: c,
          bucket,
          isMeasured,
          quizAttemptsCount: quizQs,
          latestQuizScore,
          lastStudiedLabel: c.lastReviewedAt ? formatShortDate(c.lastReviewedAt) : 'Not studied yet',
          nextRevisionLabel: c.nextRevisionAt ? formatShortDate(c.nextRevisionAt) : 'Not scheduled',
          suggestedAction,
          recommendedPractice,
        });
      }
    }
    return out;
  }, [scopedSubjects]);

  const filteredTiles = useMemo(() => {
    return allTiles.filter((t) => {
      if (heatmapFilter === 'all') return true;
      return t.bucket === heatmapFilter;
    });
  }, [allTiles, heatmapFilter]);

  const groupedBySubject = useMemo(() => {
    const map = new Map<string, { subjectName: string; tiles: ConceptTileData[] }>();
    for (const tile of filteredTiles) {
      const existing = map.get(tile.subjectId);
      if (existing) existing.tiles.push(tile);
      else map.set(tile.subjectId, { subjectName: tile.subjectName, tiles: [tile] });
    }
    return Array.from(map.entries());
  }, [filteredTiles]);

  const activeTile = useMemo(() => {
    if (filteredTiles.length === 0) return null;
    if (selectedTileKey) {
      const match = filteredTiles.find((t) => `${t.subjectId}:${t.concept.id}` === selectedTileKey);
      if (match) return match;
    }
    return [...filteredTiles].sort((a, b) => a.concept.mastery - b.concept.mastery)[0];
  }, [filteredTiles, selectedTileKey]);

  // Revision Timeline groupings from actual student schedule data
  const timelineGroups = useMemo(() => {
    const buckets: Record<TimelineGroupKey, typeof trendData.series[number]['points']> = {
      overdue: [],
      due_today: [],
      due_tomorrow: [],
      due_2_3: [],
      due_4_7: [],
      upcoming: [],
    };
    for (const ser of trendData.series) {
      for (const pt of ser.points) {
        buckets[getTimelineBucket(pt.daysToNextRevision)].push(pt);
      }
    }
    for (const k of Object.keys(buckets) as TimelineGroupKey[]) {
      buckets[k].sort((a, b) => a.daysToNextRevision - b.daysToNextRevision || a.mastery - b.mastery);
    }
    return buckets;
  }, [trendData]);

  const forecastMaxCount = Math.max(1, ...trendData.loadForecast.map((b) => b.dueCount));

  if (subjects.length === 0) {
    return (
      <div className="cb-steel-card rounded-2xl p-10 text-center space-y-3">
        <Info className="w-7 h-7 text-[#55C7B0] mx-auto" />
        <h3 className="font-display text-lg font-semibold text-slate-900 dark:text-[#F0F3F6]">
          No learning analytics yet
        </h3>
        <p className="text-xs sm:text-sm text-slate-600 dark:text-[#A3ADBA] max-w-md mx-auto">
          Add a subject or upload your first PDF/PPTX/image notes to unlock your Concept Mastery Heatmap and Revision Timeline.
        </p>
      </div>
    );
  }

  return (
    <section className="space-y-6" aria-label="Concept Mastery and Revision Analytics">
      {selectedSubjectId !== 'ALL' && onSelectSubjectFilter && (
        <div className="flex justify-end">
          <button
            type="button"
            onClick={() => onSelectSubjectFilter('ALL')}
            className="text-xs font-medium text-[#0F9D85] dark:text-[#55C7B0] hover:underline"
          >
            Show All Subjects ({subjects.length})
          </button>
        </div>
      )}

      {/* 1. Subject Progress Overview (Readable Horizontal Stacked Breakdown) */}
      <div
        data-testid="d3-subject-progress-panel"
        className="cb-steel-card border border-slate-200 dark:border-[#394553] rounded-2xl overflow-hidden"
      >
        <div className="px-5 py-3.5 border-b border-slate-200 dark:border-[#394553] bg-slate-50/70 dark:bg-[#20262E] flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            <BarChart3 className="w-4 h-4 text-[#55C7B0]" aria-hidden="true" />
            <h2 className="font-display text-sm sm:text-base font-semibold text-slate-900 dark:text-[#F0F3F6]">
              Subject Mastery Overview
            </h2>
          </div>
          <div className="flex flex-wrap items-center gap-3 text-[11px] text-slate-600 dark:text-[#A3ADBA]">
            <span className="inline-flex items-center gap-1.5">
              <span className="w-2.5 h-2.5 rounded-xs bg-emerald-500 inline-block" /> Mastered
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="w-2.5 h-2.5 rounded-xs bg-[#536273] inline-block" /> Learning
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="w-2.5 h-2.5 rounded-xs bg-amber-500 inline-block" /> Needs Revision
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="w-2.5 h-2.5 rounded-xs bg-slate-400 inline-block" /> Not Started
            </span>
          </div>
        </div>

        <div className="p-5 space-y-3.5">
          {progressData.map((row) => {
            const total = Math.max(1, row.totalConcepts);
            return (
              <div key={row.subjectId} className="space-y-1.5">
                <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                  <span className="font-semibold text-slate-900 dark:text-[#F0F3F6]">
                    {row.subjectName}
                  </span>
                  <span className="text-slate-600 dark:text-[#A3ADBA] tabular-nums">
                    {row.masteredCount}/{row.totalConcepts} mastered · Avg mastery{' '}
                    <strong className="text-slate-900 dark:text-[#F0F3F6]">{row.progressPercent}%</strong>
                    {row.overdueCount > 0 ? ` · ${row.overdueCount} overdue` : ''}
                  </span>
                </div>
                <div className="w-full h-3 rounded-full bg-slate-200 dark:bg-[#171B21] overflow-hidden flex">
                  {row.totalConcepts > 0 && (
                    <>
                      <div
                        style={{ width: `${(row.masteredCount / total) * 100}%` }}
                        className="bg-emerald-500 h-full"
                        title={`Mastered: ${row.masteredCount}`}
                      />
                      <div
                        style={{ width: `${(row.inProgressCount / total) * 100}%` }}
                        className="bg-[#536273] h-full"
                        title={`In Progress: ${row.inProgressCount}`}
                      />
                      <div
                        style={{ width: `${(row.needsRevisionCount / total) * 100}%` }}
                        className="bg-amber-500 h-full"
                        title={`Needs Revision: ${row.needsRevisionCount}`}
                      />
                      <div
                        style={{ width: `${(row.notStartedCount / total) * 100}%` }}
                        className="bg-slate-400/60 h-full"
                        title={`Not Started: ${row.notStartedCount}`}
                      />
                    </>
                  )}
                </div>
              </div>
            );
          })}
        </div>
      </div>

      {/* 2. A. CONCEPT MASTERY HEATMAP (Readable Grouped Concept Tiles + Detail Inspector) */}
      <div
        data-testid="d3-mastery-heatmap-panel"
        className="cb-steel-card border border-slate-200 dark:border-[#394553] rounded-2xl overflow-hidden"
      >
        <div className="px-5 py-4 border-b border-slate-200 dark:border-[#394553] bg-slate-50/70 dark:bg-[#20262E] space-y-3">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div>
              <div className="flex items-center gap-2">
                <Grid3X3 className="w-4 h-4 text-[#55C7B0]" aria-hidden="true" />
                <h2 className="font-display text-base font-semibold text-slate-900 dark:text-[#F0F3F6]">
                  Concept Mastery Heatmap
                </h2>
              </div>
              <p className="text-xs text-slate-600 dark:text-[#A3ADBA] mt-0.5">
                Shows how well you understand each concept ({allTiles.length} total). Click any concept tile for detailed scores &amp; next steps.
              </p>
            </div>

            {/* Simple Student-Friendly Filters */}
            <div className="flex flex-wrap gap-1.5" role="group" aria-label="Filter concepts by mastery level">
              {(
                [
                  { id: 'all', label: `All (${allTiles.length})` },
                  { id: 'strong', label: 'Strong (85%+)' },
                  { id: 'practice', label: 'Needs practice' },
                  { id: 'weak', label: 'Weak (<50%)' },
                  { id: 'unstudied', label: 'Not studied' },
                ] as Array<{ id: HeatmapFilter; label: string }>
              ).map((f) => (
                <button
                  key={f.id}
                  type="button"
                  data-testid={`heatmap-filter-${f.id}`}
                  onClick={() => setHeatmapFilter(f.id)}
                  className={`px-3 py-1.5 rounded-lg text-xs font-medium border transition-colors ${
                    heatmapFilter === f.id
                      ? 'bg-slate-900 text-white dark:bg-[#55C7B0] dark:text-[#171B21] border-slate-900 dark:border-[#55C7B0]'
                      : 'bg-white dark:bg-[#171B21] border-slate-300 dark:border-[#394553] text-slate-700 dark:text-[#A3ADBA]'
                  }`}
                >
                  {f.label}
                </button>
              ))}
            </div>
          </div>

          {/* Clear Color Legend */}
          <div className="flex flex-wrap items-center gap-x-4 gap-y-1.5 text-[11px] text-slate-600 dark:text-[#A3ADBA]">
            {(['strong', 'good', 'practice', 'weak', 'unstudied'] as MasteryBucket[]).map((b) => (
              <span key={b} className="inline-flex items-center gap-1.5">
                <span className={`w-2.5 h-2.5 rounded-xs ${BUCKET_STYLES[b].dotClass}`} />
                <span>{BUCKET_STYLES[b].description}</span>
              </span>
            ))}
          </div>
        </div>

        <div className="p-5 grid grid-cols-1 xl:grid-cols-12 gap-5 items-start">
          {/* Responsive Spaced Tile Grid */}
          <div className="xl:col-span-8 space-y-5">
            {groupedBySubject.length === 0 ? (
              <div className="p-8 rounded-xl bg-slate-50 dark:bg-[#20262E] border border-slate-200 dark:border-[#394553] text-center text-xs text-slate-600 dark:text-[#A3ADBA]">
                No concepts match this filter right now. Try selecting &ldquo;All&rdquo; or studying more concepts from your subjects.
              </div>
            ) : (
              groupedBySubject.map(([subjId, group]) => (
                <div key={subjId} className="space-y-2.5">
                  <div className="text-xs font-semibold uppercase tracking-wider text-slate-500 dark:text-[#A8B5C4]">
                    {group.subjectName} ({group.tiles.length})
                  </div>
                  <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
                    {group.tiles.map((tile) => {
                      const tileKey = `${tile.subjectId}:${tile.concept.id}`;
                      const isSelected =
                        activeTile &&
                        `${activeTile.subjectId}:${activeTile.concept.id}` === tileKey;
                      const style = BUCKET_STYLES[tile.bucket];
                      return (
                        <button
                          key={tileKey}
                          type="button"
                          data-testid={`heatmap-tile-${tile.concept.id}`}
                          onClick={() => setSelectedTileKey(tileKey)}
                          className={`text-left rounded-xl p-3.5 border transition-all flex flex-col justify-between gap-2.5 ${
                            style.cardClass
                          } ${isSelected ? 'ring-2 ring-[#55C7B0]' : ''}`}
                        >
                          <div className="space-y-1">
                            <div className="flex items-start justify-between gap-2">
                              <span className="font-display text-sm font-bold text-slate-900 dark:text-[#F0F3F6] leading-snug">
                                {tile.concept.name}
                              </span>
                              <span className={`px-2 py-0.5 rounded-md text-[11px] font-mono font-bold shrink-0 ${style.badgeClass}`}>
                                {tile.isMeasured ? `${tile.concept.mastery}%` : '—'}
                              </span>
                            </div>
                            <div className="text-[11px] text-slate-600 dark:text-[#A3ADBA] truncate">
                              {tile.chapterName}
                            </div>
                          </div>

                          <div className="pt-2 border-t border-black/5 dark:border-white/10 space-y-1 text-[11px]">
                            <div className="text-slate-600 dark:text-[#A3ADBA] flex items-center justify-between">
                              <span>Studied:</span>
                              <span className="font-medium text-slate-800 dark:text-[#F0F3F6]">
                                {tile.lastStudiedLabel}
                              </span>
                            </div>
                            <div className="text-slate-700 dark:text-[#A8B5C4] font-medium truncate">
                              → {tile.suggestedAction}
                            </div>
                          </div>
                        </button>
                      );
                    })}
                  </div>
                </div>
              ))
            )}
          </div>

          {/* Click-to-Inspect Concept Detail Panel */}
          <div
            data-testid="heatmap-inspector"
            className="xl:col-span-4 rounded-2xl bg-slate-50 dark:bg-[#20262E] border border-slate-200 dark:border-[#394553] p-5 space-y-4 sticky top-20"
          >
            {activeTile ? (
              <>
                <div className="space-y-1.5">
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-[11px] font-semibold uppercase tracking-wider text-[#0F9D85] dark:text-[#55C7B0]">
                      Concept Inspector
                    </span>
                    <span
                      className={`px-2 py-0.5 rounded text-[11px] font-mono font-bold ${
                        BUCKET_STYLES[activeTile.bucket].badgeClass
                      }`}
                    >
                      {activeTile.isMeasured ? `${activeTile.concept.mastery}%` : 'Unstudied'}
                    </span>
                  </div>
                  <h3 className="font-display text-lg font-bold text-slate-900 dark:text-[#F0F3F6]">
                    {activeTile.concept.name}
                  </h3>
                  <p className="text-xs text-slate-600 dark:text-[#A3ADBA]">
                    {activeTile.subjectName} · {activeTile.chapterName}
                  </p>
                </div>

                <p className="text-xs sm:text-sm text-slate-700 dark:text-[#F0F3F6] leading-relaxed bg-white dark:bg-[#171B21] p-3.5 rounded-xl border border-slate-200 dark:border-[#394553]">
                  {activeTile.concept.summary || 'Open Study Workspace to explore explanation and evidence for this concept.'}
                </p>

                <dl className="grid grid-cols-2 gap-2.5 text-xs">
                  <div className="p-2.5 rounded-lg bg-white dark:bg-[#171B21] border border-slate-200 dark:border-[#394553]">
                    <dt className="text-slate-500 dark:text-[#A3ADBA]">Quiz Performance</dt>
                    <dd className="font-semibold text-slate-900 dark:text-[#F0F3F6] mt-0.5">
                      {activeTile.latestQuizScore !== null
                        ? `${activeTile.latestQuizScore}% (${activeTile.quizAttemptsCount} Qs)`
                        : 'No quiz yet'}
                    </dd>
                  </div>
                  <div className="p-2.5 rounded-lg bg-white dark:bg-[#171B21] border border-slate-200 dark:border-[#394553]">
                    <dt className="text-slate-500 dark:text-[#A3ADBA]">Last Studied</dt>
                    <dd className="font-semibold text-slate-900 dark:text-[#F0F3F6] mt-0.5">
                      {activeTile.lastStudiedLabel}
                    </dd>
                  </div>
                  <div className="p-2.5 rounded-lg bg-white dark:bg-[#171B21] border border-slate-200 dark:border-[#394553] col-span-2">
                    <dt className="text-slate-500 dark:text-[#A3ADBA]">Next Revision Date</dt>
                    <dd className="font-semibold text-slate-900 dark:text-[#F0F3F6] mt-0.5">
                      {activeTile.nextRevisionLabel}
                    </dd>
                  </div>
                </dl>

                <div className="p-3 rounded-xl bg-[#55C7B0]/10 border border-[#55C7B0]/30 text-xs text-slate-800 dark:text-[#F0F3F6] space-y-1">
                  <div className="font-semibold text-[#0F9D85] dark:text-[#55C7B0]">
                    Recommended Practice
                  </div>
                  <p className="text-slate-700 dark:text-[#A3ADBA] leading-relaxed">
                    {activeTile.recommendedPractice}
                  </p>
                </div>

                <div className="flex flex-col sm:flex-row gap-2">
                  <button
                    type="button"
                    data-testid="inspector-open-study"
                    onClick={() =>
                      onSelectSubject(
                        activeTile.subjectId,
                        'study',
                        'explain',
                        activeTile.concept.id
                      )
                    }
                    className="flex-1 inline-flex items-center justify-center gap-1.5 px-4 py-2.5 rounded-xl text-xs font-semibold bg-slate-900 hover:bg-slate-800 dark:bg-[#55C7B0] dark:hover:bg-[#66d4bd] text-white dark:text-[#171B21]"
                  >
                    <BookOpen className="w-3.5 h-3.5" />
                    <span>Open in Study</span>
                  </button>
                  <button
                    type="button"
                    onClick={() =>
                      onSelectSubject(
                        activeTile.subjectId,
                        'practice',
                        undefined,
                        activeTile.concept.id
                      )
                    }
                    className="inline-flex items-center justify-center gap-1.5 px-3.5 py-2.5 rounded-xl text-xs font-semibold border border-slate-300 dark:border-[#536273] bg-white dark:bg-[#252D37] text-slate-800 dark:text-[#F0F3F6]"
                  >
                    <ClipboardCheck className="w-3.5 h-3.5" />
                    <span>Practice</span>
                  </button>
                </div>
              </>
            ) : (
              <div className="text-xs text-slate-500 dark:text-[#A3ADBA] py-6 text-center">
                Select any concept card on the left to view mastery details and study links.
              </div>
            )}
          </div>
        </div>
      </div>

      {/* 3. B. TIME-TO-NEXT-REVISION TRENDS (Clear Revision Timeline + 10-Day Due Load) */}
      <div
        data-testid="d3-revision-trends-panel"
        className="cb-steel-card border border-slate-200 dark:border-[#394553] rounded-2xl overflow-hidden"
      >
        <div className="px-5 py-4 border-b border-slate-200 dark:border-[#394553] bg-slate-50/70 dark:bg-[#20262E] flex flex-wrap items-center justify-between gap-3">
          <div>
            <div className="flex items-center gap-2">
              <TrendingUp className="w-4 h-4 text-[#55C7B0]" aria-hidden="true" />
              <h2 className="font-display text-base font-semibold text-slate-900 dark:text-[#F0F3F6]">
                Time-to-Next-Revision Trends
              </h2>
            </div>
            <p className="text-xs text-slate-600 dark:text-[#A3ADBA] mt-0.5">
              See when each concept is scheduled for revision next across your subjects.
            </p>
          </div>

          <div
            className="inline-flex p-1 rounded-xl bg-slate-200/80 dark:bg-[#171B21] border border-transparent dark:border-[#394553]"
            role="group"
            aria-label="Revision timeline view mode"
          >
            <button
              type="button"
              onClick={() => setTrendMode('trajectory')}
              className={`px-3 py-1.5 text-xs font-semibold rounded-lg transition-colors ${
                trendMode === 'trajectory'
                  ? 'bg-white dark:bg-[#536273] text-slate-900 dark:text-[#F0F3F6] shadow-xs'
                  : 'text-slate-600 dark:text-[#A3ADBA]'
              }`}
            >
              Subject Trajectory
            </button>
            <button
              type="button"
              onClick={() => setTrendMode('forecast')}
              className={`px-3 py-1.5 text-xs font-semibold rounded-lg transition-colors ${
                trendMode === 'forecast'
                  ? 'bg-white dark:bg-[#536273] text-slate-900 dark:text-[#F0F3F6] shadow-xs'
                  : 'text-slate-600 dark:text-[#A3ADBA]'
              }`}
            >
              10-Day Due Load
            </button>
          </div>
        </div>

        <div className="p-5 space-y-6">
          {trendMode === 'trajectory' ? (
            <div className="space-y-4">
              {trendData.series.length === 0 ? (
                <div className="p-6 rounded-xl bg-slate-50 dark:bg-[#20262E] border border-slate-200 dark:border-[#394553] text-xs text-slate-600 dark:text-[#A3ADBA] text-center">
                  No concepts with revision dates yet. Study concepts or generate a plan in Revision Planner.
                </div>
              ) : (
                <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                  {trendData.series.map((series) => (
                    <div
                      key={series.subjectId}
                      className="rounded-xl bg-slate-50 dark:bg-[#20262E] border border-slate-200 dark:border-[#394553] p-4 space-y-3"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-display text-sm font-bold text-slate-900 dark:text-[#F0F3F6]">
                          {series.subjectName}
                        </span>
                        <button
                          type="button"
                          onClick={() => onSelectSubject(series.subjectId, 'planner')}
                          className="text-[11px] font-semibold text-[#0F9D85] dark:text-[#55C7B0] hover:underline"
                        >
                          Open Planner →
                        </button>
                      </div>
                      <div className="space-y-2">
                        {series.points.slice(0, 5).map((pt) => {
                          const tKey = getTimelineBucket(pt.daysToNextRevision);
                          return (
                            <div
                              key={pt.conceptId}
                              className="flex items-center justify-between gap-2 p-2.5 rounded-lg bg-white dark:bg-[#171B21] border border-slate-200 dark:border-[#394553] text-xs"
                            >
                              <div className="min-w-0">
                                <div className="font-semibold text-slate-900 dark:text-[#F0F3F6] truncate">
                                  {pt.conceptName}
                                </div>
                                <div className="text-[11px] text-slate-500 dark:text-[#A3ADBA]">
                                  Mastery {pt.mastery}% · {pt.revisionLabel}
                                </div>
                              </div>
                              <span
                                className={`px-2 py-0.5 rounded-md border text-[11px] font-semibold shrink-0 ${TIMELINE_LABELS[tKey].pillClass}`}
                              >
                                {pt.revisionLabel}
                              </span>
                            </div>
                          );
                        })}
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          ) : (
            /* Clean Readable 10-Day Due Load Bar Chart */
            <div className="space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-slate-600 dark:text-[#A3ADBA]">
                <span>Number of concepts needing revision on each of the next 10 days</span>
                <div className="flex items-center gap-3">
                  <span className="inline-flex items-center gap-1.5">
                    <span className="w-2.5 h-2.5 rounded-xs bg-rose-500 inline-block" /> Includes overdue
                  </span>
                  <span className="inline-flex items-center gap-1.5">
                    <span className="w-2.5 h-2.5 rounded-xs bg-[#55C7B0] inline-block" /> Scheduled due
                  </span>
                </div>
              </div>

              <div className="overflow-x-auto pb-2">
                <div className="min-w-[560px] grid grid-cols-10 gap-2.5 items-end h-48 pt-6 px-3 rounded-xl bg-slate-50 dark:bg-[#20262E] border border-slate-200 dark:border-[#394553]">
                  {trendData.loadForecast.slice(0, 10).map((b) => {
                    const heightPct = Math.round((b.dueCount / forecastMaxCount) * 100);
                    const hasOverdue = b.dayOffset === 0 && b.overdueCount > 0;
                    return (
                      <div
                        key={b.dayOffset}
                        onMouseEnter={() => setHoveredBucketDay(b.dayOffset)}
                        onMouseLeave={() => setHoveredBucketDay(null)}
                        title={`${b.dayOffset === 0 ? 'Today' : b.label}: ${b.dueCount} concept(s) due${b.overdueCount > 0 ? ` (${b.overdueCount} overdue)` : ''}`}
                        className="flex flex-col items-center justify-end h-full gap-1.5 relative"
                      >
                        {hoveredBucketDay === b.dayOffset && (
                          <div className="absolute -top-2 z-10 px-2 py-1 rounded bg-[#171B21] text-[#F0F3F6] border border-[#536273] text-[10px] whitespace-nowrap shadow-md">
                            {b.dueCount} due{b.overdueCount > 0 ? ` (${b.overdueCount} overdue)` : ''}
                          </div>
                        )}
                        <span className="text-[11px] font-mono font-bold text-slate-900 dark:text-[#F0F3F6]">
                          {b.dueCount}
                        </span>
                        <div className="w-full flex-1 flex items-end">
                          <div
                            style={{ height: `${Math.max(b.dueCount > 0 ? 14 : 4, heightPct)}%` }}
                            className={`w-full rounded-t-lg transition-all ${
                              hasOverdue
                                ? 'bg-rose-500'
                                : b.dueCount > 0
                                  ? 'bg-[#55C7B0]'
                                  : isDark
                                    ? 'bg-[#394553]/50'
                                    : 'bg-slate-300/70'
                            }`}
                          />
                        </div>
                        <span className="text-[11px] font-medium text-slate-600 dark:text-[#A3ADBA] pb-2">
                          {b.dayOffset === 0 ? 'Today' : b.label}
                        </span>
                      </div>
                    );
                  })}
                </div>
              </div>
            </div>
          )}

          {/* Understandable Bucketed Timeline List */}
          <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-3.5">
            {(
              ['overdue', 'due_today', 'due_tomorrow', 'due_2_3', 'due_4_7', 'upcoming'] as TimelineGroupKey[]
            ).map((groupKey) => {
              const items = timelineGroups[groupKey];
              const meta = TIMELINE_LABELS[groupKey];
              return (
                <div
                  key={groupKey}
                  className="rounded-xl bg-slate-50 dark:bg-[#20262E] border border-slate-200 dark:border-[#394553] p-3.5 space-y-2.5"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-xs font-semibold text-slate-900 dark:text-[#F0F3F6] flex items-center gap-1.5">
                      {groupKey === 'overdue' || groupKey === 'due_today' ? (
                        <Clock className="w-3.5 h-3.5 text-amber-500" />
                      ) : groupKey === 'upcoming' ? (
                        <CheckCircle2 className="w-3.5 h-3.5 text-emerald-500" />
                      ) : (
                        <CalendarClock className="w-3.5 h-3.5 text-[#55C7B0]" />
                      )}
                      {meta.title}
                    </span>
                    <span className={`px-2 py-0.5 rounded text-[11px] font-mono border ${meta.pillClass}`}>
                      {items.length}
                    </span>
                  </div>

                  {items.length === 0 ? (
                    <div className="text-[11px] text-slate-500 dark:text-[#7D8B99] py-2">
                      None scheduled in this window.
                    </div>
                  ) : (
                    <div className="space-y-2">
                      {items.slice(0, 4).map((item) => (
                        <div
                          key={`${item.subjectId}:${item.conceptId}`}
                          className="p-2.5 rounded-lg bg-white dark:bg-[#171B21] border border-slate-200 dark:border-[#394553] flex items-center justify-between gap-2 text-xs"
                        >
                          <div className="min-w-0">
                            <div className="font-semibold text-slate-900 dark:text-[#F0F3F6] truncate">
                              {item.conceptName}
                            </div>
                            <div className="text-[11px] text-slate-500 dark:text-[#A3ADBA] truncate">
                              {item.subjectName} · {item.mastery}% · {item.revisionLabel}
                            </div>
                          </div>
                          <button
                            type="button"
                            onClick={() => onSelectSubject(item.subjectId, 'planner')}
                            className="inline-flex items-center gap-1 px-2 py-1 rounded text-[11px] font-medium text-[#0F9D85] dark:text-[#55C7B0] hover:underline shrink-0"
                          >
                            <span>Planner</span>
                            <ArrowRight className="w-3 h-3" />
                          </button>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              );
            })}
          </div>

          {/* Required Plain-Language Guidance Explanation */}
          <p className="text-xs sm:text-sm text-slate-700 dark:text-[#A8B5C4] bg-slate-50 dark:bg-[#20262E] border border-slate-200 dark:border-[#394553] rounded-xl px-4 py-3 leading-relaxed">
            Your upcoming revision schedule helps you decide what to study next. Complete overdue concepts first, then revise the concepts due today.
          </p>
        </div>
      </div>
    </section>
  );
}

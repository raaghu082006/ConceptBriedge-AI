import type { ConceptNode, ConceptStatus, DifficultyLevel, Subject } from '../types/learning';
import { calculateDifficultyWeightedCadence } from './revisionPlanner';

const DAY_MS = 24 * 60 * 60 * 1000;

export type MasteryBand = 'critical' | 'developing' | 'proficient' | 'mastered';

export interface SubjectProgressDatum {
  subjectId: string;
  subjectName: string;
  category: string;
  progressPercent: number;
  masteredCount: number;
  inProgressCount: number;
  needsRevisionCount: number;
  notStartedCount: number;
  totalConcepts: number;
  overdueCount: number;
  avgDaysToRevision: number | null;
}

export interface HeatmapConceptCell {
  subjectId: string;
  subjectName: string;
  conceptId: string;
  conceptName: string;
  topic: string;
  difficulty: DifficultyLevel;
  mastery: number;
  masteryBand: MasteryBand;
  status: ConceptStatus;
  daysToNextRevision: number | null;
  effectiveDaysToRevision: number;
  revisionStatusLabel: string;
}

export interface SubjectHeatmapRow {
  subjectId: string;
  subjectName: string;
  category: string;
  cells: HeatmapConceptCell[];
}

export interface RevisionTrendPoint {
  index: number;
  subjectId: string;
  subjectName: string;
  conceptId: string;
  conceptName: string;
  mastery: number;
  difficulty: DifficultyLevel;
  daysToNextRevision: number;
  isOverdue: boolean;
  isUnscheduled: boolean;
  revisionLabel: string;
}

export interface SubjectRevisionTrendSeries {
  subjectId: string;
  subjectName: string;
  category: string;
  colorIndex: number;
  points: RevisionTrendPoint[];
  overdueCount: number;
  avgDaysToRevision: number;
}

export interface RevisionLoadBucket {
  dayOffset: number;
  label: string;
  dueCount: number;
  overdueCount: number;
  bySubject: Record<string, number>;
}

export interface RevisionTrendsPayload {
  series: SubjectRevisionTrendSeries[];
  loadForecast: RevisionLoadBucket[];
  minDays: number;
  maxDays: number;
  maxConceptCount: number;
}

export function getMasteryBand(mastery: number): MasteryBand {
  if (mastery < 50) return 'critical';
  if (mastery < 70) return 'developing';
  if (mastery < 85) return 'proficient';
  return 'mastered';
}

export function computeConceptRevisionDelta(
  concept: ConceptNode,
  startOfTodayMs: number
): {
  daysToNextRevision: number | null;
  effectiveDaysToRevision: number;
  isOverdue: boolean;
  isUnscheduled: boolean;
  revisionStatusLabel: string;
} {
  if (concept.nextRevisionAt) {
    const nextMs = new Date(concept.nextRevisionAt).getTime();
    if (!Number.isNaN(nextMs)) {
      const diff = Math.floor((nextMs - startOfTodayMs) / DAY_MS);
      if (diff < 0) {
        return {
          daysToNextRevision: diff,
          effectiveDaysToRevision: diff,
          isOverdue: true,
          isUnscheduled: false,
          revisionStatusLabel: `${Math.abs(diff)}d overdue`,
        };
      }
      if (diff === 0) {
        return {
          daysToNextRevision: 0,
          effectiveDaysToRevision: 0,
          isOverdue: false,
          isUnscheduled: false,
          revisionStatusLabel: 'Due today',
        };
      }
      return {
        daysToNextRevision: diff,
        effectiveDaysToRevision: diff,
        isOverdue: false,
        isUnscheduled: false,
        revisionStatusLabel: `In ${diff}d`,
      };
    }
  }

  const cadence = calculateDifficultyWeightedCadence(concept);
  if (concept.lastReviewedAt) {
    const lastMs = new Date(concept.lastReviewedAt).getTime();
    if (!Number.isNaN(lastMs)) {
      const diff = Math.floor((lastMs + cadence * DAY_MS - startOfTodayMs) / DAY_MS);
      return {
        daysToNextRevision: diff,
        effectiveDaysToRevision: diff,
        isOverdue: diff < 0,
        isUnscheduled: false,
        revisionStatusLabel:
          diff < 0 ? `${Math.abs(diff)}d overdue` : diff === 0 ? 'Due today' : `In ${diff}d`,
      };
    }
  }

  const fallbackDays = concept.mastery < 50 ? 0 : cadence;
  return {
    daysToNextRevision: null,
    effectiveDaysToRevision: fallbackDays,
    isOverdue: false,
    isUnscheduled: true,
    revisionStatusLabel: concept.mastery < 50 ? 'Unscheduled (Immediate)' : `Unscheduled (~${fallbackDays}d)`,
  };
}

function getStartOfTodayMs(nowIso: string): number {
  const d = new Date(nowIso);
  return Date.UTC(d.getUTCFullYear(), d.getUTCMonth(), d.getUTCDate());
}

/**
 * Computes per-subject progress and mastery-tier counts for D3 progress charts.
 */
export function buildSubjectProgressData(
  subjects: Subject[],
  nowIso: string = new Date().toISOString()
): SubjectProgressDatum[] {
  const startOfTodayMs = getStartOfTodayMs(nowIso);

  return subjects.map((subject) => {
    const concepts = subject.concepts;
    const total = concepts.length;
    const progressPercent =
      total === 0
        ? 0
        : Math.round(
            concepts.reduce((sum, c) => sum + Math.max(0, Math.min(100, c.mastery)), 0) / total
          );

    let masteredCount = 0;
    let inProgressCount = 0;
    let needsRevisionCount = 0;
    let notStartedCount = 0;
    let overdueCount = 0;
    const revisionDays: number[] = [];

    for (const c of concepts) {
      if (c.status === 'mastered') masteredCount += 1;
      else if (c.status === 'in_progress') inProgressCount += 1;
      else if (c.status === 'needs_revision') needsRevisionCount += 1;
      else notStartedCount += 1;

      const delta = computeConceptRevisionDelta(c, startOfTodayMs);
      if (delta.isOverdue || c.status === 'needs_revision') {
        overdueCount += 1;
      }
      revisionDays.push(delta.effectiveDaysToRevision);
    }

    const avgDaysToRevision =
      revisionDays.length === 0
        ? null
        : Number(
            (revisionDays.reduce((a, b) => a + b, 0) / revisionDays.length).toFixed(1)
          );

    return {
      subjectId: subject.id,
      subjectName: subject.name,
      category: subject.category,
      progressPercent,
      masteredCount,
      inProgressCount,
      needsRevisionCount,
      notStartedCount,
      totalConcepts: total,
      overdueCount,
      avgDaysToRevision,
    };
  });
}

/**
 * Transforms all subjects into ordered heatmap rows for D3 concept mastery rendering.
 */
export function buildMasteryHeatmapData(
  subjects: Subject[],
  nowIso: string = new Date().toISOString()
): { rows: SubjectHeatmapRow[]; maxColumns: number } {
  const startOfTodayMs = getStartOfTodayMs(nowIso);
  let maxColumns = 0;

  const rows: SubjectHeatmapRow[] = subjects.map((subject) => {
    const cells: HeatmapConceptCell[] = subject.concepts.map((c) => {
      const delta = computeConceptRevisionDelta(c, startOfTodayMs);
      return {
        subjectId: subject.id,
        subjectName: subject.name,
        conceptId: c.id,
        conceptName: c.name,
        topic: c.topic,
        difficulty: c.difficulty,
        mastery: c.mastery,
        masteryBand: getMasteryBand(c.mastery),
        status: c.status,
        daysToNextRevision: delta.daysToNextRevision,
        effectiveDaysToRevision: delta.effectiveDaysToRevision,
        revisionStatusLabel: delta.revisionStatusLabel,
      };
    });

    maxColumns = Math.max(maxColumns, cells.length);

    return {
      subjectId: subject.id,
      subjectName: subject.name,
      category: subject.category,
      cells,
    };
  });

  return { rows, maxColumns };
}

/**
 * Builds D3-ready time-to-next-revision trend series per subject and a daily due forecast.
 */
export function buildRevisionTrendData(
  subjects: Subject[],
  nowIso: string = new Date().toISOString()
): RevisionTrendsPayload {
  const startOfTodayMs = getStartOfTodayMs(nowIso);
  let minDays = 0;
  let maxDays = 7;
  let maxConceptCount = 1;

  const series: SubjectRevisionTrendSeries[] = subjects.map((subject, subjectIdx) => {
    // Order concepts by urgency/daysToNextRevision so each subject shows a clear trajectory
    const rawPoints = subject.concepts.map((c) => {
      const delta = computeConceptRevisionDelta(c, startOfTodayMs);
      return {
        concept: c,
        ...delta,
      };
    });

    rawPoints.sort((a, b) => a.effectiveDaysToRevision - b.effectiveDaysToRevision);

    const points: RevisionTrendPoint[] = rawPoints.map((item, idx) => {
      minDays = Math.min(minDays, item.effectiveDaysToRevision);
      maxDays = Math.max(maxDays, item.effectiveDaysToRevision);

      return {
        index: idx,
        subjectId: subject.id,
        subjectName: subject.name,
        conceptId: item.concept.id,
        conceptName: item.concept.name,
        mastery: item.concept.mastery,
        difficulty: item.concept.difficulty,
        daysToNextRevision: item.effectiveDaysToRevision,
        isOverdue: item.isOverdue,
        isUnscheduled: item.isUnscheduled,
        revisionLabel: item.revisionStatusLabel,
      };
    });

    maxConceptCount = Math.max(maxConceptCount, points.length);
    const overdueCount = points.filter((p) => p.isOverdue).length;
    const avgDays =
      points.length === 0
        ? 0
        : Number(
            (points.reduce((s, p) => s + p.daysToNextRevision, 0) / points.length).toFixed(1)
          );

    return {
      subjectId: subject.id,
      subjectName: subject.name,
      category: subject.category,
      colorIndex: subjectIdx,
      points,
      overdueCount,
      avgDaysToRevision: avgDays,
    };
  });

  // Build 10-day forecast buckets (Overdue <= -1 consolidated into Today/Overdue, then +1d..+9d)
  const loadForecast: RevisionLoadBucket[] = Array.from({ length: 10 }, (_, dayOffset) => {
    const label =
      dayOffset === 0 ? 'Today / Overdue' : dayOffset === 1 ? '+1d' : `+${dayOffset}d`;
    return {
      dayOffset,
      label,
      dueCount: 0,
      overdueCount: 0,
      bySubject: {},
    };
  });

  for (const s of series) {
    for (const pt of s.points) {
      const bucketIdx = pt.daysToNextRevision <= 0 ? 0 : pt.daysToNextRevision;
      if (bucketIdx >= 0 && bucketIdx < loadForecast.length) {
        const bucket = loadForecast[bucketIdx];
        bucket.dueCount += 1;
        if (pt.daysToNextRevision < 0) {
          bucket.overdueCount += 1;
        }
        bucket.bySubject[s.subjectId] = (bucket.bySubject[s.subjectId] ?? 0) + 1;
      }
    }
  }

  return {
    series,
    loadForecast,
    minDays: Math.min(-1, minDays),
    maxDays: Math.max(7, maxDays),
    maxConceptCount,
  };
}

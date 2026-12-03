import type { ConceptGap, ConceptNode, DifficultyLevel, Subject } from '../types/learning';
import { detectConceptGaps } from './learningEngine';

export interface PlannedRevisionSession {
  id: string;
  dayIndex: number; // 0 = Today, 1 = Tomorrow, ..., 6
  dayLabel: string;
  dateIso: string;
  subjectId: string;
  subjectName: string;
  subjectCategory: string;
  concept: ConceptNode;
  cadenceDays: number;
  priorityScore: number;
  urgency: 'gap_blocker' | 'overdue' | 'due_today' | 'scheduled';
  reason: string;
  isRepeatInWeek: boolean;
}

export interface RevisionDayPlan {
  dayIndex: number;
  dayLabel: string;
  dateLabel: string;
  sessions: PlannedRevisionSession[];
}

export interface SmartRevisionPlan {
  days: RevisionDayPlan[];
  priorityQueue: Array<{
    subjectId: string;
    subjectName: string;
    subjectCategory: string;
    concept: ConceptNode;
    cadenceDays: number;
    priorityScore: number;
    urgency: PlannedRevisionSession['urgency'];
    reason: string;
  }>;
  metrics: {
    totalWeeklySessions: number;
    dueTodayCount: number;
    gapBlockerCount: number;
    highDifficultySessionCount: number;
    avgCadenceByDifficulty: Record<DifficultyLevel, number>;
  };
}

export interface PlannerOptions {
  subjectFilterId?: string; // 'ALL' or specific subject ID
  difficultyFilter?: 'all' | DifficultyLevel;
  dailyCapacity?: number; // sessions per day (default 3)
  horizonDays?: number; // default 7
  nowIso?: string;
}

const DAY_MS = 24 * 60 * 60 * 1000;

/**
 * Computes the recommended spaced-repetition interval (in days) for a concept.
 * Higher-difficulty concepts always receive shorter intervals (more frequent revision)
 * than lower-difficulty concepts at equivalent mastery levels.
 */
export function calculateDifficultyWeightedCadence(
  concept: ConceptNode,
  gapInfo?: ConceptGap
): number {
  let baseDays: number;
  if (concept.mastery < 50) {
    baseDays = 2;
  } else if (concept.mastery < 70) {
    baseDays = 4;
  } else if (concept.mastery < 85) {
    baseDays = 7;
  } else {
    baseDays = 12;
  }

  const difficultyMultiplier: Record<DifficultyLevel, number> = {
    advanced: 0.45,
    intermediate: 0.72,
    foundational: 1.0,
  };

  let cadence = Math.max(1, Math.round(baseDays * difficultyMultiplier[concept.difficulty]));

  if (gapInfo?.gapType === 'prerequisite_gap') {
    cadence = 1;
  } else if (gapInfo?.gapType === 'revision_gap' || concept.status === 'needs_revision') {
    cadence = Math.min(cadence, concept.difficulty === 'advanced' ? 1 : 2);
  }

  return cadence;
}

/**
 * Computes a priority score (higher = revise sooner) combining prerequisite gaps,
 * low mastery, concept difficulty frequency weight, and overdue status.
 */
export function computeRevisionPriorityScore(
  concept: ConceptNode,
  gapInfo: ConceptGap | undefined,
  daysUntilDue: number
): number {
  const masteryNeed = Math.max(0, 100 - concept.mastery); // 0..100
  const difficultyWeight: Record<DifficultyLevel, number> = {
    advanced: 24,
    intermediate: 12,
    foundational: 0,
  };

  let score = masteryNeed + difficultyWeight[concept.difficulty];

  if (gapInfo?.gapType === 'prerequisite_gap') {
    score += 45 + gapInfo.blockedConcepts.length * 10;
  } else if (gapInfo?.gapType === 'revision_gap' || concept.status === 'needs_revision') {
    score += 22;
  }

  if (daysUntilDue < 0) {
    score += Math.min(30, Math.abs(daysUntilDue) * 6);
  } else if (daysUntilDue === 0) {
    score += 12;
  }

  if (concept.status === 'not_started') {
    score -= 10; // prioritize active/learned material ahead of untouched concepts unless gap-flagged
  }

  return Math.round(score);
}

/**
 * Generates a cross-subject, difficulty-aware 7-day Smart Revision Plan.
 */
export function generateSmartRevisionPlan(
  subjects: Subject[],
  options: PlannerOptions = {}
): SmartRevisionPlan {
  const {
    subjectFilterId = 'ALL',
    difficultyFilter = 'all',
    dailyCapacity = 3,
    horizonDays = 7,
    nowIso = new Date().toISOString(),
  } = options;

  const nowDate = new Date(nowIso);
  const startOfTodayMs = Date.UTC(
    nowDate.getUTCFullYear(),
    nowDate.getUTCMonth(),
    nowDate.getUTCDate()
  );

  const scopedSubjects =
    subjectFilterId === 'ALL'
      ? subjects
      : subjects.filter((s) => s.id === subjectFilterId);

  interface CandidateItem {
    subject: Subject;
    concept: ConceptNode;
    gapInfo?: ConceptGap;
    cadenceDays: number;
    firstDueOffset: number; // 0..horizonDays-1
    priorityScore: number;
    urgency: PlannedRevisionSession['urgency'];
    reason: string;
  }

  const candidates: CandidateItem[] = [];
  const cadenceBuckets: Record<DifficultyLevel, number[]> = {
    advanced: [],
    intermediate: [],
    foundational: [],
  };

  for (const subject of scopedSubjects) {
    const gaps = detectConceptGaps(subject.concepts, subject.assessments);
    const gapMap = new Map<string, ConceptGap>();
    for (const g of gaps) {
      gapMap.set(g.prerequisiteConcept.id, g);
    }

    for (const concept of subject.concepts) {
      if (difficultyFilter !== 'all' && concept.difficulty !== difficultyFilter) {
        continue;
      }

      const gapInfo = gapMap.get(concept.id);
      const cadenceDays = calculateDifficultyWeightedCadence(concept, gapInfo);
      cadenceBuckets[concept.difficulty].push(cadenceDays);

      // Determine how many days until next review based on lastReviewedAt or nextRevisionAt
      let rawDueDays = 0;
      if (concept.nextRevisionAt) {
        const nextMs = new Date(concept.nextRevisionAt).getTime();
        rawDueDays = Math.floor((nextMs - startOfTodayMs) / DAY_MS);
      } else if (concept.lastReviewedAt) {
        const lastMs = new Date(concept.lastReviewedAt).getTime();
        rawDueDays = Math.floor((lastMs + cadenceDays * DAY_MS - startOfTodayMs) / DAY_MS);
      } else if (concept.status === 'not_started') {
        rawDueDays = 2; // schedule untouched foundational/core material gently
      }

      const effectiveOffset =
        gapInfo || concept.status === 'needs_revision'
          ? 0
          : Math.max(0, Math.min(horizonDays - 1, rawDueDays));

      const priorityScore = computeRevisionPriorityScore(concept, gapInfo, rawDueDays);

      let urgency: PlannedRevisionSession['urgency'] = 'scheduled';
      if (gapInfo?.gapType === 'prerequisite_gap') {
        urgency = 'gap_blocker';
      } else if (rawDueDays < 0 || concept.status === 'needs_revision') {
        urgency = 'overdue';
      } else if (rawDueDays === 0) {
        urgency = 'due_today';
      }

      let reason: string;
      if (gapInfo) {
        reason = gapInfo.reason;
      } else if (concept.difficulty === 'advanced') {
        reason = `High-difficulty material (${concept.mastery}% mastery) · revised every ${cadenceDays}d for retention.`;
      } else if (concept.status === 'needs_revision') {
        reason = `Mastery at ${concept.mastery}% — targeted review needed every ${cadenceDays}d.`;
      } else {
        reason = `${concept.difficulty === 'intermediate' ? 'Intermediate' : 'Foundational'} review (${concept.mastery}% mastery) · ${cadenceDays}d cadence.`;
      }

      candidates.push({
        subject,
        concept,
        gapInfo,
        cadenceDays,
        firstDueOffset: effectiveOffset,
        priorityScore,
        urgency,
        reason,
      });
    }
  }

  candidates.sort((a, b) => b.priorityScore - a.priorityScore);

  // Build horizon days
  const days: RevisionDayPlan[] = Array.from({ length: horizonDays }, (_, idx) => {
    const d = new Date(startOfTodayMs + idx * DAY_MS);
    const dayLabel =
      idx === 0
        ? 'Today'
        : idx === 1
          ? 'Tomorrow'
          : d.toLocaleDateString('en-US', { weekday: 'short', timeZone: 'UTC' });
    const dateLabel = d.toLocaleDateString('en-US', {
      month: 'short',
      day: 'numeric',
      timeZone: 'UTC',
    });
    return {
      dayIndex: idx,
      dayLabel,
      dateLabel,
      sessions: [],
    };
  });

  const safeCapacity = Math.max(1, Math.min(8, dailyCapacity));

  // Track which day indices each concept is already placed on to avoid duplicate on same day
  const placedOnDay = new Set<string>();

  function placeSession(
    candidate: CandidateItem,
    targetDay: number,
    isRepeatInWeek: boolean
  ): boolean {
    for (let offset = 0; offset < horizonDays; offset++) {
      const dayIdx = targetDay + offset;
      if (dayIdx >= horizonDays) break;
      const key = `${dayIdx}:${candidate.subject.id}:${candidate.concept.id}`;
      if (placedOnDay.has(key)) continue;
      if (days[dayIdx].sessions.length < safeCapacity) {
        placedOnDay.add(key);
        const dateIso = new Date(startOfTodayMs + dayIdx * DAY_MS).toISOString();
        days[dayIdx].sessions.push({
          id: `plan-${dayIdx}-${candidate.subject.id}-${candidate.concept.id}`,
          dayIndex: dayIdx,
          dayLabel: days[dayIdx].dayLabel,
          dateIso,
          subjectId: candidate.subject.id,
          subjectName: candidate.subject.name,
          subjectCategory: candidate.subject.category,
          concept: candidate.concept,
          cadenceDays: candidate.cadenceDays,
          priorityScore: candidate.priorityScore,
          urgency: candidate.urgency,
          reason: isRepeatInWeek
            ? `Follow-up reinforcement (${candidate.concept.difficulty} · ${candidate.cadenceDays}d cadence).`
            : candidate.reason,
          isRepeatInWeek,
        });
        return true;
      }
    }
    return false;
  }

  // Pass 1: Place initial session for top priority candidates
  for (const cand of candidates) {
    placeSession(cand, cand.firstDueOffset, false);
  }

  // Pass 2: Schedule repeat sessions within the 7-day horizon for frequent-cadence items
  // (primarily high-difficulty and gap concepts whose cadenceDays <= 4)
  for (const cand of candidates) {
    if (cand.cadenceDays > 4) continue;
    const step = Math.max(2, cand.cadenceDays);
    let nextDay = cand.firstDueOffset + step;
    while (nextDay < horizonDays) {
      placeSession(cand, nextDay, true);
      nextDay += step;
    }
  }

  const allPlanned = days.flatMap((d) => d.sessions);
  const dueTodayCount = candidates.filter(
    (c) => c.urgency === 'gap_blocker' || c.urgency === 'overdue' || c.urgency === 'due_today'
  ).length;
  const gapBlockerCount = candidates.filter((c) => c.urgency === 'gap_blocker').length;
  const highDifficultySessionCount = allPlanned.filter(
    (s) => s.concept.difficulty === 'advanced'
  ).length;

  function avg(arr: number[], fallback: number): number {
    if (arr.length === 0) return fallback;
    return Number((arr.reduce((a, b) => a + b, 0) / arr.length).toFixed(1));
  }

  return {
    days,
    priorityQueue: candidates.map((c) => ({
      subjectId: c.subject.id,
      subjectName: c.subject.name,
      subjectCategory: c.subject.category,
      concept: c.concept,
      cadenceDays: c.cadenceDays,
      priorityScore: c.priorityScore,
      urgency: c.urgency,
      reason: c.reason,
    })),
    metrics: {
      totalWeeklySessions: allPlanned.length,
      dueTodayCount,
      gapBlockerCount,
      highDifficultySessionCount,
      avgCadenceByDifficulty: {
        advanced: avg(cadenceBuckets.advanced, 2),
        intermediate: avg(cadenceBuckets.intermediate, 4),
        foundational: avg(cadenceBuckets.foundational, 6),
      },
    },
  };
}

export interface DailyPlanItem {
  id: string;
  order: number;
  subjectId: string;
  subjectName: string;
  subjectCategory: string;
  concept: ConceptNode;
  tier: 'below_50' | 'overdue_due' | 'upcoming';
  nextRevisionStatus: 'overdue' | 'due_today' | 'upcoming' | 'unscheduled';
  nextRevisionLabel: string;
  suggestedMinutes: number;
  cadenceDays: number;
  rationale: string;
}

export interface ConsolidatedDailyPlan {
  generatedAtIso: string;
  items: DailyPlanItem[];
  summary: {
    totalItems: number;
    totalMinutes: number;
    below50Count: number;
    overdueOrDueCount: number;
    subjectsCoveredCount: number;
  };
  nextRevisionUpdates: Array<{
    subjectId: string;
    conceptId: string;
    nextRevisionAt: string;
  }>;
}

export interface AutoScheduleOptions {
  maxItems?: number;
  nowIso?: string;
}

function formatShortUtcDate(ms: number): string {
  return new Date(ms).toLocaleDateString('en-US', {
    month: 'short',
    day: 'numeric',
    timeZone: 'UTC',
  });
}

/**
 * Analyzes `nextRevisionAt` and `mastery` across ALL subjects to produce a
 * consolidated daily study plan, strictly prioritizing concepts with mastery < 50%.
 */
export function generateConsolidatedDailyPlan(
  subjects: Subject[],
  options: AutoScheduleOptions = {}
): ConsolidatedDailyPlan {
  const { maxItems = 5, nowIso = new Date().toISOString() } = options;
  const nowDate = new Date(nowIso);
  const startOfTodayMs = Date.UTC(
    nowDate.getUTCFullYear(),
    nowDate.getUTCMonth(),
    nowDate.getUTCDate()
  );

  const difficultyRank: Record<DifficultyLevel, number> = {
    advanced: 0,
    intermediate: 1,
    foundational: 2,
  };

  const revisionStatusRank: Record<DailyPlanItem['nextRevisionStatus'], number> = {
    overdue: 0,
    due_today: 1,
    unscheduled: 2,
    upcoming: 3,
  };

  const tierRank: Record<DailyPlanItem['tier'], number> = {
    below_50: 0,
    overdue_due: 1,
    upcoming: 2,
  };

  interface AnalyzedEntry {
    subject: Subject;
    concept: ConceptNode;
    tier: DailyPlanItem['tier'];
    nextRevisionStatus: DailyPlanItem['nextRevisionStatus'];
    nextRevisionLabel: string;
    diffDays: number;
    suggestedMinutes: number;
    cadenceDays: number;
    rationale: string;
  }

  const entries: AnalyzedEntry[] = [];
  const nextRevisionUpdates: ConsolidatedDailyPlan['nextRevisionUpdates'] = [];

  for (const subject of subjects) {
    const gaps = detectConceptGaps(subject.concepts, subject.assessments);
    const gapMap = new Map<string, ConceptGap>();
    for (const g of gaps) {
      gapMap.set(g.prerequisiteConcept.id, g);
    }

    for (const concept of subject.concepts) {
      const gapInfo = gapMap.get(concept.id);
      const cadenceDays = calculateDifficultyWeightedCadence(concept, gapInfo);

      let nextRevisionStatus: DailyPlanItem['nextRevisionStatus'] = 'unscheduled';
      let nextRevisionLabel = 'Unscheduled';
      let diffDays = concept.mastery < 50 ? 0 : 2;

      if (concept.nextRevisionAt) {
        const nextMs = new Date(concept.nextRevisionAt).getTime();
        if (!Number.isNaN(nextMs)) {
          diffDays = Math.floor((nextMs - startOfTodayMs) / DAY_MS);
          const dateStr = formatShortUtcDate(nextMs);
          if (diffDays < 0) {
            nextRevisionStatus = 'overdue';
            nextRevisionLabel = `Overdue · ${dateStr}`;
          } else if (diffDays === 0) {
            nextRevisionStatus = 'due_today';
            nextRevisionLabel = `Due Today · ${dateStr}`;
          } else {
            nextRevisionStatus = 'upcoming';
            nextRevisionLabel = `Next · ${dateStr}`;
          }
        }
      }

      const isBelow50 = concept.mastery < 50;
      const tier: DailyPlanItem['tier'] = isBelow50
        ? 'below_50'
        : nextRevisionStatus === 'overdue' ||
            nextRevisionStatus === 'due_today' ||
            concept.status === 'needs_revision'
          ? 'overdue_due'
          : 'upcoming';

      const suggestedMinutes = isBelow50
        ? concept.difficulty === 'advanced'
          ? 40
          : 30
        : concept.mastery < 75
          ? 25
          : 15;

      let rationale: string;
      if (isBelow50) {
        const revContext =
          nextRevisionStatus === 'unscheduled'
            ? 'No revision date assigned yet'
            : nextRevisionStatus === 'overdue'
              ? `Revision overdue (${nextRevisionLabel.replace('Overdue · ', '')})`
              : nextRevisionStatus === 'due_today'
                ? 'Due for review today'
                : `Pulling forward from ${nextRevisionLabel.replace('Next · ', '')}`;
        rationale = `Below 50% mastery (${concept.mastery}%) · ${revContext} — prioritized for ${suggestedMinutes}m focused recovery.`;
      } else if (tier === 'overdue_due') {
        rationale = `${nextRevisionStatus === 'overdue' ? 'Overdue review' : 'Due today'} (${concept.mastery}% mastery) · ${suggestedMinutes}m consolidation.`;
      } else {
        rationale = `Scheduled maintenance (${concept.mastery}% mastery) · ${suggestedMinutes}m recall check.`;
      }

      // Sync nextRevisionAt when missing or when <50% mastery was pushed far into the future
      if (!concept.nextRevisionAt || (isBelow50 && nextRevisionStatus === 'upcoming')) {
        const targetOffsetDays = isBelow50 ? 0 : cadenceDays;
        const targetIso = new Date(
          startOfTodayMs + targetOffsetDays * DAY_MS + 12 * 60 * 60 * 1000
        ).toISOString();
        nextRevisionUpdates.push({
          subjectId: subject.id,
          conceptId: concept.id,
          nextRevisionAt: targetIso,
        });
      }

      entries.push({
        subject,
        concept,
        tier,
        nextRevisionStatus,
        nextRevisionLabel,
        diffDays,
        suggestedMinutes,
        cadenceDays,
        rationale,
      });
    }
  }

  entries.sort((a, b) => {
    const tierDiff = tierRank[a.tier] - tierRank[b.tier];
    if (tierDiff !== 0) return tierDiff;

    if (a.tier === 'below_50') {
      const statusDiff =
        revisionStatusRank[a.nextRevisionStatus] - revisionStatusRank[b.nextRevisionStatus];
      if (statusDiff !== 0) return statusDiff;
      const masteryDiff = a.concept.mastery - b.concept.mastery;
      if (masteryDiff !== 0) return masteryDiff;
      return difficultyRank[a.concept.difficulty] - difficultyRank[b.concept.difficulty];
    }

    const dueDiff = a.diffDays - b.diffDays;
    if (dueDiff !== 0) return dueDiff;
    const masteryDiff = a.concept.mastery - b.concept.mastery;
    if (masteryDiff !== 0) return masteryDiff;
    return difficultyRank[a.concept.difficulty] - difficultyRank[b.concept.difficulty];
  });

  const safeLimit = Math.max(1, Math.min(10, maxItems));
  const below50Total = entries.filter((e) => e.tier === 'below_50').length;
  const targetCount = Math.min(entries.length, Math.max(safeLimit, Math.min(10, below50Total)));
  const selected = entries.slice(0, targetCount);

  const items: DailyPlanItem[] = selected.map((entry, idx) => ({
    id: `auto-${entry.subject.id}-${entry.concept.id}`,
    order: idx + 1,
    subjectId: entry.subject.id,
    subjectName: entry.subject.name,
    subjectCategory: entry.subject.category,
    concept: entry.concept,
    tier: entry.tier,
    nextRevisionStatus: entry.nextRevisionStatus,
    nextRevisionLabel: entry.nextRevisionLabel,
    suggestedMinutes: entry.suggestedMinutes,
    cadenceDays: entry.cadenceDays,
    rationale: entry.rationale,
  }));

  const subjectsCovered = new Set(items.map((i) => i.subjectId));

  return {
    generatedAtIso: nowIso,
    items,
    summary: {
      totalItems: items.length,
      totalMinutes: items.reduce((sum, i) => sum + i.suggestedMinutes, 0),
      below50Count: items.filter((i) => i.tier === 'below_50').length,
      overdueOrDueCount: items.filter(
        (i) => i.nextRevisionStatus === 'overdue' || i.nextRevisionStatus === 'due_today'
      ).length,
      subjectsCoveredCount: subjectsCovered.size,
    },
    nextRevisionUpdates,
  };
}

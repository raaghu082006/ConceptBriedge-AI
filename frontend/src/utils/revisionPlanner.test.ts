import test from 'node:test';
import assert from 'node:assert/strict';
import {
  calculateDifficultyWeightedCadence,
  computeRevisionPriorityScore,
  generateConsolidatedDailyPlan,
  generateSmartRevisionPlan,
} from './revisionPlanner';
import type { ConceptNode, Subject } from '../types/learning';

function makeConcept(
  overrides: Partial<ConceptNode> & { id: string; name: string }
): ConceptNode {
  return {
    topic: 'General',
    summary: `${overrides.name} summary`,
    difficulty: 'foundational',
    mastery: 60,
    status: 'in_progress',
    prerequisites: [],
    relatedConcepts: [],
    practiceCount: 2,
    ...overrides,
  };
}

function makeSubject(id: string, name: string, category: string, concepts: ConceptNode[]): Subject {
  return {
    id,
    name,
    category,
    level: 'Undergraduate',
    description: `${name} course`,
    pedagogyFocus: 'Adaptive',
    createdAt: '2026-11-01T00:00:00.000Z',
    updatedAt: '2026-12-01T00:00:00.000Z',
    materials: [],
    chapters: [],
    concepts,
    conversations: [],
    assessments: [],
  };
}

test('calculateDifficultyWeightedCadence assigns shorter intervals to high-difficulty concepts at equal mastery', () => {
  const foundational = makeConcept({
    id: 'f1',
    name: 'Basic Rule',
    difficulty: 'foundational',
    mastery: 78,
    status: 'mastered',
  });
  const intermediate = makeConcept({
    id: 'i1',
    name: 'Core Method',
    difficulty: 'intermediate',
    mastery: 78,
    status: 'mastered',
  });
  const advanced = makeConcept({
    id: 'a1',
    name: 'Advanced Synthesis',
    difficulty: 'advanced',
    mastery: 78,
    status: 'mastered',
  });

  const fDays = calculateDifficultyWeightedCadence(foundational);
  const iDays = calculateDifficultyWeightedCadence(intermediate);
  const aDays = calculateDifficultyWeightedCadence(advanced);

  assert.ok(aDays < iDays, `Expected advanced (${aDays}d) < intermediate (${iDays}d)`);
  assert.ok(iDays < fDays, `Expected intermediate (${iDays}d) < foundational (${fDays}d)`);
});

test('generateSmartRevisionPlan schedules high-difficulty concepts more frequently than foundational concepts across subjects', () => {
  const mathSubject = makeSubject('s1', 'Calculus', 'Science', [
    makeConcept({
      id: 'm-found',
      name: 'Linear Equations',
      difficulty: 'foundational',
      mastery: 80,
      status: 'mastered',
      lastReviewedAt: '2026-12-02T00:00:00.000Z',
    }),
    makeConcept({
      id: 'm-adv',
      name: 'Multivariable Stokes Theorem',
      difficulty: 'advanced',
      mastery: 62,
      status: 'in_progress',
      lastReviewedAt: '2026-12-01T00:00:00.000Z',
    }),
  ]);

  const historySubject = makeSubject('s2', 'World History', 'Arts & Humanities', [
    makeConcept({
      id: 'h-gap',
      name: 'Industrial Trade Networks',
      difficulty: 'foundational',
      mastery: 45,
      status: 'needs_revision',
    }),
    makeConcept({
      id: 'h-adv',
      name: 'Post-1945 Geopolitics',
      difficulty: 'advanced',
      mastery: 50,
      status: 'in_progress',
      prerequisites: ['h-gap'],
    }),
  ]);

  const plan = generateSmartRevisionPlan([mathSubject, historySubject], {
    dailyCapacity: 4,
    horizonDays: 7,
    nowIso: '2026-12-03T10:00:00.000Z',
  });

  const allSessions = plan.days.flatMap((d) => d.sessions);
  const advSessions = allSessions.filter((s) => s.concept.id === 'm-adv');
  const foundSessions = allSessions.filter((s) => s.concept.id === 'm-found');

  assert.ok(
    advSessions.length > foundSessions.length,
    `Expected advanced topic (${advSessions.length} sessions) to be scheduled more frequently than foundational (${foundSessions.length} sessions)`
  );

  // Prerequisite gap blocker must appear at the very top of priorityQueue
  assert.equal(plan.priorityQueue[0].concept.id, 'h-gap');
  assert.equal(plan.priorityQueue[0].urgency, 'gap_blocker');
  assert.ok(
    plan.metrics.avgCadenceByDifficulty.advanced <
      plan.metrics.avgCadenceByDifficulty.foundational
  );
});

test('generateSmartRevisionPlan respects subject and difficulty filters', () => {
  const bio = makeSubject('bio', 'Biology', 'Science', [
    makeConcept({ id: 'b1', name: 'Cell Structure', difficulty: 'foundational', mastery: 75 }),
    makeConcept({ id: 'b2', name: 'Oxidative Phosphorylation', difficulty: 'advanced', mastery: 45 }),
  ]);
  const econ = makeSubject('econ', 'Economics', 'Commerce & Business', [
    makeConcept({ id: 'e1', name: 'Supply & Demand', difficulty: 'foundational', mastery: 85 }),
  ]);

  const filtered = generateSmartRevisionPlan([bio, econ], {
    subjectFilterId: 'bio',
    difficultyFilter: 'advanced',
    nowIso: '2026-12-03T10:00:00.000Z',
  });

  assert.equal(filtered.priorityQueue.length, 1);
  assert.equal(filtered.priorityQueue[0].concept.id, 'b2');
  assert.ok(
    filtered.days.flatMap((d) => d.sessions).every((s) => s.subjectId === 'bio')
  );
});

test('computeRevisionPriorityScore ranks prerequisite gap blockers ahead of non-blocking topics', () => {
  const blocker = makeConcept({
    id: 'p1',
    name: 'Algebra',
    difficulty: 'foundational',
    mastery: 55,
    status: 'needs_revision',
  });
  const regular = makeConcept({
    id: 'r1',
    name: 'Vectors',
    difficulty: 'intermediate',
    mastery: 55,
    status: 'in_progress',
  });

  const blockerScore = computeRevisionPriorityScore(
    blocker,
    {
      id: 'gap-1',
      prerequisiteConcept: blocker,
      blockedConcepts: [regular],
      gapType: 'prerequisite_gap',
      severity: 'high',
      reason: 'Blocking Vectors',
    },
    0
  );
  const regularScore = computeRevisionPriorityScore(regular, undefined, 0);

  assert.ok(blockerScore > regularScore);
});

test('generateConsolidatedDailyPlan prioritizes mastery below 50% across all subjects ahead of >=50% overdue items', () => {
  const math = makeSubject('math', 'Calculus', 'Science', [
    makeConcept({
      id: 'm-overdue-55',
      name: 'Algebra Overdue',
      mastery: 55,
      status: 'needs_revision',
      nextRevisionAt: '2026-11-28T12:00:00.000Z', // very overdue, but >= 50%
    }),
    makeConcept({
      id: 'm-low-44',
      name: 'Integration by Parts',
      difficulty: 'advanced',
      mastery: 44,
      status: 'in_progress',
      nextRevisionAt: '2026-12-05T12:00:00.000Z', // future date, but < 50%
    }),
  ]);

  const history = makeSubject('hist', 'World History', 'Arts & Humanities', [
    makeConcept({
      id: 'h-low-32',
      name: 'Decolonization',
      difficulty: 'advanced',
      mastery: 32,
      status: 'not_started', // no nextRevisionAt yet, < 50%
    }),
    makeConcept({
      id: 'h-high-90',
      name: 'Industrialization',
      mastery: 90,
      status: 'mastered',
      nextRevisionAt: '2026-12-06T12:00:00.000Z',
    }),
  ]);

  const plan = generateConsolidatedDailyPlan([math, history], {
    maxItems: 4,
    nowIso: '2026-12-03T10:00:00.000Z',
  });

  assert.equal(plan.summary.below50Count, 2);
  assert.equal(plan.summary.subjectsCoveredCount, 2);

  // First two items must strictly be the <50% mastery concepts
  assert.equal(plan.items[0].tier, 'below_50');
  assert.equal(plan.items[1].tier, 'below_50');
  assert.ok(plan.items[0].concept.mastery < 50);
  assert.ok(plan.items[1].concept.mastery < 50);

  // Overdue 55% follows after <50% tier
  assert.equal(plan.items[2].concept.id, 'm-overdue-55');
  assert.equal(plan.items[2].tier, 'overdue_due');
  assert.equal(plan.items[2].nextRevisionStatus, 'overdue');

  // Unscheduled / pushed-out <50% concepts receive nextRevisionUpdates
  assert.ok(
    plan.nextRevisionUpdates.some((u) => u.conceptId === 'h-low-32'),
    'Expected unscheduled <50% concept to receive a nextRevisionAt update'
  );
  assert.ok(
    plan.nextRevisionUpdates.some((u) => u.conceptId === 'm-low-44'),
    'Expected future-dated <50% concept to be pulled forward with a nextRevisionAt update'
  );
});

test('generateConsolidatedDailyPlan orders <50% concepts by nextRevisionAt urgency then lowest mastery', () => {
  const bio = makeSubject('bio', 'Biology', 'Science', [
    makeConcept({
      id: 'b-due',
      name: 'Cellular Respiration',
      mastery: 48,
      nextRevisionAt: '2026-12-03T09:00:00.000Z', // due today
    }),
    makeConcept({
      id: 'b-overdue',
      name: 'Enzyme Kinetics',
      mastery: 45,
      nextRevisionAt: '2026-12-01T09:00:00.000Z', // overdue
    }),
    makeConcept({
      id: 'b-unsched',
      name: 'Gene Regulation',
      mastery: 30,
      // unscheduled
    }),
  ]);

  const plan = generateConsolidatedDailyPlan([bio], {
    maxItems: 5,
    nowIso: '2026-12-03T10:00:00.000Z',
  });

  assert.deepEqual(
    plan.items.map((i) => i.concept.id),
    ['b-overdue', 'b-due', 'b-unsched']
  );
  assert.equal(plan.summary.totalMinutes, 90); // 30 + 30 + 30
});

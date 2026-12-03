import test from 'node:test';
import assert from 'node:assert/strict';
import {
  applyAssessmentResultsToConcepts,
  computeGraphLayout,
  computeSubjectMetrics,
  detectConceptGaps,
  generateLearningPath,
  generateRevisionSchedule,
} from './learningEngine';
import type { AssessmentRecord, ConceptNode, Subject } from '../types/learning';

function makeConcept(overrides: Partial<ConceptNode> & { id: string; name: string }): ConceptNode {
  return {
    topic: 'General',
    summary: `${overrides.name} summary`,
    difficulty: 'foundational',
    mastery: 0,
    status: 'not_started',
    prerequisites: [],
    relatedConcepts: [],
    practiceCount: 0,
    ...overrides,
  };
}

test('detectConceptGaps identifies math prerequisite gap (Algebra before Calculus) without hardcoding', () => {
  const concepts: ConceptNode[] = [
    makeConcept({
      id: 'c-alg',
      name: 'Algebraic Manipulation',
      difficulty: 'foundational',
      mastery: 45,
      status: 'needs_revision',
      practiceCount: 2,
    }),
    makeConcept({
      id: 'c-lim',
      name: 'Limits & Continuity',
      difficulty: 'intermediate',
      mastery: 40,
      status: 'in_progress',
      prerequisites: ['c-alg'],
      practiceCount: 1,
    }),
    makeConcept({
      id: 'c-int',
      name: 'Definite Integrals',
      difficulty: 'advanced',
      mastery: 25,
      status: 'in_progress',
      prerequisites: ['c-lim'],
      practiceCount: 1,
    }),
  ];

  const gaps = detectConceptGaps(concepts);
  assert.ok(gaps.length >= 1);
  assert.equal(gaps[0].prerequisiteConcept.id, 'c-alg');
  assert.equal(gaps[0].gapType, 'prerequisite_gap');
  assert.equal(gaps[0].severity, 'high');
  assert.equal(gaps[0].blockedConcepts.length, 2);
});

test('detectConceptGaps works across Biology and Economics subjects symmetrically', () => {
  const bioConcepts: ConceptNode[] = [
    makeConcept({
      id: 'bio-cell',
      name: 'Cell Organelles & Membrane Transport',
      mastery: 50,
      status: 'in_progress',
      practiceCount: 1,
    }),
    makeConcept({
      id: 'bio-resp',
      name: 'Cellular Respiration & ATP Synthesis',
      difficulty: 'advanced',
      mastery: 30,
      status: 'needs_revision',
      prerequisites: ['bio-cell'],
      practiceCount: 1,
    }),
  ];

  const bioGaps = detectConceptGaps(bioConcepts);
  assert.equal(bioGaps[0].prerequisiteConcept.id, 'bio-cell');
  assert.equal(bioGaps[0].blockedConcepts[0].id, 'bio-resp');

  const econAssessments: AssessmentRecord[] = [
    {
      id: 'a-1',
      title: 'Equilibrium Quiz',
      conceptIds: ['econ-eq'],
      questions: [],
      scorePercent: 40,
      weakConceptIds: ['econ-eq'],
      createdAt: '2026-12-01T10:00:00.000Z',
    },
  ];
  const econConcepts: ConceptNode[] = [
    makeConcept({
      id: 'econ-sd',
      name: 'Supply and Demand Curves',
      mastery: 55,
      status: 'in_progress',
      practiceCount: 1,
    }),
    makeConcept({
      id: 'econ-eq',
      name: 'Market Equilibrium & Price Elasticity',
      difficulty: 'advanced',
      mastery: 35,
      status: 'in_progress',
      prerequisites: ['econ-sd'],
      practiceCount: 1,
    }),
  ];

  const econGaps = detectConceptGaps(econConcepts, econAssessments);
  assert.equal(econGaps[0].prerequisiteConcept.id, 'econ-sd');
  assert.equal(econGaps[0].gapType, 'prerequisite_gap');
});

test('generateLearningPath orders prerequisites before dependents and prioritizes gaps', () => {
  const concepts: ConceptNode[] = [
    makeConcept({
      id: 'c3',
      name: 'Advanced Synthesis',
      difficulty: 'advanced',
      mastery: 20,
      status: 'not_started',
      prerequisites: ['c2'],
    }),
    makeConcept({
      id: 'c2',
      name: 'Core Mechanism',
      difficulty: 'intermediate',
      mastery: 50,
      status: 'in_progress',
      prerequisites: ['c1'],
      practiceCount: 1,
    }),
    makeConcept({
      id: 'c1',
      name: 'Foundational Principle',
      difficulty: 'foundational',
      mastery: 48,
      status: 'needs_revision',
      practiceCount: 2,
    }),
  ];

  const path = generateLearningPath(concepts);
  assert.deepEqual(
    path.map((s) => s.concept.id),
    ['c1', 'c2', 'c3']
  );
  assert.equal(path[0].stepType, 'fix_gap');
  assert.equal(path[0].isUnlocked, true);
  assert.equal(path[1].isUnlocked, false);
});

test('applyAssessmentResultsToConcepts updates mastery, status, weakConceptIds, and revision dates', () => {
  const concepts: ConceptNode[] = [
    makeConcept({ id: 'c1', name: 'Grammar Tenses', mastery: 70, status: 'in_progress', practiceCount: 1 }),
    makeConcept({ id: 'c2', name: 'Subjunctive Mood', mastery: 60, status: 'in_progress', practiceCount: 1 }),
  ];

  const result = applyAssessmentResultsToConcepts(
    concepts,
    [
      { conceptId: 'c1', isCorrect: true },
      { conceptId: 'c2', isCorrect: false },
    ],
    '2026-12-03T00:00:00.000Z'
  );

  assert.equal(result.scorePercent, 50);
  assert.deepEqual(result.weakConceptIds, ['c2']);
  const c1 = result.updatedConcepts.find((c) => c.id === 'c1')!;
  const c2 = result.updatedConcepts.find((c) => c.id === 'c2')!;
  assert.equal(c1.mastery, 88);
  assert.equal(c1.status, 'mastered');
  assert.equal(c2.mastery, 45);
  assert.equal(c2.status, 'needs_revision');
});

test('generateRevisionSchedule prioritizes overdue concepts before upcoming ones', () => {
  const now = '2026-12-03T12:00:00.000Z';
  const concepts: ConceptNode[] = [
    makeConcept({
      id: 'future',
      name: 'Upcoming Topic',
      mastery: 90,
      status: 'mastered',
      practiceCount: 3,
      nextRevisionAt: '2026-12-08T12:00:00.000Z',
    }),
    makeConcept({
      id: 'overdue',
      name: 'Overdue Topic',
      mastery: 52,
      status: 'needs_revision',
      practiceCount: 2,
      nextRevisionAt: '2026-12-01T12:00:00.000Z',
    }),
  ];

  const schedule = generateRevisionSchedule(concepts, now);
  assert.equal(schedule.length, 2);
  assert.equal(schedule[0].concept.id, 'overdue');
  assert.equal(schedule[0].urgency, 'overdue');
  assert.equal(schedule[1].concept.id, 'future');
  assert.equal(schedule[1].urgency, 'upcoming');
});

test('computeGraphLayout assigns increasing X coordinates by prerequisite depth', () => {
  const concepts: ConceptNode[] = [
    makeConcept({ id: 'a', name: 'Base' }),
    makeConcept({ id: 'b', name: 'Middle', prerequisites: ['a'] }),
    makeConcept({ id: 'c', name: 'Top', prerequisites: ['b'] }),
  ];

  const layout = computeGraphLayout(concepts);
  const byId = new Map(layout.nodes.map((n) => [n.concept.id, n]));
  assert.ok(byId.get('a')!.x < byId.get('b')!.x);
  assert.ok(byId.get('b')!.x < byId.get('c')!.x);
});

test('computeSubjectMetrics calculates progress and recommends upload for empty custom subject', () => {
  const emptySubject: Subject = {
    id: 'subj-empty',
    name: 'Japanese Literature',
    category: 'Arts & Humanities',
    level: 'Undergraduate',
    description: 'Classical and modern Japanese texts',
    pedagogyFocus: 'Reading comprehension',
    createdAt: '2026-12-01T00:00:00.000Z',
    updatedAt: '2026-12-01T00:00:00.000Z',
    materials: [],
    chapters: [],
    concepts: [],
    conversations: [],
    assessments: [],
  };

  const metrics = computeSubjectMetrics(emptySubject);
  assert.equal(metrics.progressPercent, 0);
  assert.equal(metrics.nextRecommendedActivity.actionType, 'upload');
});

import test from 'node:test';
import assert from 'node:assert/strict';
import {
  buildMasteryHeatmapData,
  buildRevisionTrendData,
  buildSubjectProgressData,
  getMasteryBand,
} from './dashboardCharts';
import type { ConceptNode, Subject } from '../types/learning';

function makeConcept(
  overrides: Partial<ConceptNode> & { id: string; name: string }
): ConceptNode {
  return {
    topic: 'General',
    summary: `${overrides.name} summary`,
    difficulty: 'intermediate',
    mastery: 65,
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

test('buildSubjectProgressData computes accurate mastery progress, status counts, and overdue counts per subject', () => {
  const calc = makeSubject('s1', 'Calculus', 'Science', [
    makeConcept({
      id: 'c1',
      name: 'Algebra',
      mastery: 50,
      status: 'needs_revision',
      nextRevisionAt: '2026-12-01T12:00:00.000Z',
    }),
    makeConcept({
      id: 'c2',
      name: 'Limits',
      mastery: 90,
      status: 'mastered',
      nextRevisionAt: '2026-12-07T12:00:00.000Z',
    }),
  ]);
  const empty = makeSubject('s2', 'Art History', 'Arts & Humanities', []);

  const data = buildSubjectProgressData([calc, empty], '2026-12-03T10:00:00.000Z');

  assert.equal(data.length, 2);
  assert.equal(data[0].progressPercent, 70);
  assert.equal(data[0].masteredCount, 1);
  assert.equal(data[0].needsRevisionCount, 1);
  assert.equal(data[0].overdueCount, 1);
  assert.equal(data[0].avgDaysToRevision, 1); // (-2 + 4) / 2 = 1.0

  assert.equal(data[1].progressPercent, 0);
  assert.equal(data[1].totalConcepts, 0);
  assert.equal(data[1].avgDaysToRevision, null);
});

test('buildMasteryHeatmapData assigns mastery bands and revision labels cleanly across subjects', () => {
  const bio = makeSubject('bio', 'Cell Biology', 'Science', [
    makeConcept({
      id: 'b1',
      name: 'Respiration',
      mastery: 42,
      status: 'in_progress',
      nextRevisionAt: '2026-12-03T09:00:00.000Z',
    }),
    makeConcept({
      id: 'b2',
      name: 'Membranes',
      mastery: 62,
      status: 'needs_revision',
      nextRevisionAt: '2026-12-01T09:00:00.000Z',
    }),
    makeConcept({
      id: 'b3',
      name: 'Organelles',
      mastery: 88,
      status: 'mastered',
      nextRevisionAt: '2026-12-08T09:00:00.000Z',
    }),
  ]);

  const { rows, maxColumns } = buildMasteryHeatmapData([bio], '2026-12-03T10:00:00.000Z');

  assert.equal(maxColumns, 3);
  assert.equal(rows[0].cells[0].masteryBand, 'critical');
  assert.equal(rows[0].cells[0].revisionStatusLabel, 'Due today');
  assert.equal(rows[0].cells[1].masteryBand, 'developing');
  assert.equal(rows[0].cells[1].revisionStatusLabel, '2d overdue');
  assert.equal(rows[0].cells[2].masteryBand, 'mastered');
  assert.equal(rows[0].cells[2].daysToNextRevision, 5);
  assert.equal(getMasteryBand(75), 'proficient');
});

test('buildRevisionTrendData orders per-subject trajectories by daysToNextRevision and populates daily forecast buckets', () => {
  const econ = makeSubject('econ', 'Economics', 'Commerce & Business', [
    makeConcept({
      id: 'e2',
      name: 'Equilibrium',
      mastery: 80,
      status: 'mastered',
      nextRevisionAt: '2026-12-06T12:00:00.000Z', // +3d
    }),
    makeConcept({
      id: 'e1',
      name: 'Policy',
      mastery: 45,
      status: 'needs_revision',
      nextRevisionAt: '2026-12-01T12:00:00.000Z', // -2d
    }),
  ]);

  const trends = buildRevisionTrendData([econ], '2026-12-03T10:00:00.000Z');

  assert.equal(trends.series.length, 1);
  assert.deepEqual(
    trends.series[0].points.map((p) => p.daysToNextRevision),
    [-2, 3]
  );
  assert.equal(trends.series[0].overdueCount, 1);
  assert.equal(trends.loadForecast[0].dueCount, 1);
  assert.equal(trends.loadForecast[0].overdueCount, 1);
  assert.equal(trends.loadForecast[3].dueCount, 1);
  assert.ok(trends.minDays <= -2);
  assert.ok(trends.maxDays >= 3);
});

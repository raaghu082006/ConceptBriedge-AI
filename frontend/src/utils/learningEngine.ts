import type {
  AssessmentRecord,
  ConceptGap,
  ConceptNode,
  LearningPathStep,
  RevisionItem,
  Subject,
  SubjectSummaryMetrics,
} from '../types/learning';

export const MASTERY_THRESHOLD = 75;
export const PREREQ_GAP_THRESHOLD = 70;

/**
 * Universal, subject-independent Concept Gap Detection Engine.
 * Works purely on prerequisite relationships, concept mastery, and assessment errors
 * without hardcoding any academic discipline.
 */
export function detectConceptGaps(
  concepts: ConceptNode[],
  assessments: AssessmentRecord[] = []
): ConceptGap[] {
  const byId = new Map<string, ConceptNode>();
  for (const c of concepts) {
    byId.set(c.id, c);
  }

  // Track weak concepts surfaced directly in recent assessments
  const weakInAssessments = new Set<string>();
  for (const assessment of assessments) {
    for (const weakId of assessment.weakConceptIds) {
      weakInAssessments.add(weakId);
    }
  }

  // Map prerequisiteId -> set of downstream dependent concepts currently struggling or blocked
  const prereqBlockMap = new Map<string, Map<string, ConceptNode>>();

  // Helper: collect all transitive prerequisites of a concept safely (cycle-guarded)
  function collectPrerequisiteChain(
    startId: string,
    visited = new Set<string>()
  ): ConceptNode[] {
    const node = byId.get(startId);
    if (!node) return [];
    const results: ConceptNode[] = [];
    for (const prereqId of node.prerequisites) {
      if (visited.has(prereqId)) continue;
      visited.add(prereqId);
      const prereqNode = byId.get(prereqId);
      if (prereqNode) {
        results.push(prereqNode);
        results.push(...collectPrerequisiteChain(prereqId, visited));
      }
    }
    return results;
  }

  for (const concept of concepts) {
    const isStrugglingOrTarget =
      concept.status === 'in_progress' ||
      concept.status === 'needs_revision' ||
      weakInAssessments.has(concept.id) ||
      (concept.practiceCount > 0 && concept.mastery < MASTERY_THRESHOLD);

    if (!isStrugglingOrTarget) continue;

    const prereqChain = collectPrerequisiteChain(concept.id);
    for (const prereq of prereqChain) {
      if (prereq.mastery < PREREQ_GAP_THRESHOLD || prereq.status === 'needs_revision') {
        if (!prereqBlockMap.has(prereq.id)) {
          prereqBlockMap.set(prereq.id, new Map());
        }
        prereqBlockMap.get(prereq.id)!.set(concept.id, concept);
      }
    }
  }

  const gaps: ConceptGap[] = [];
  const flaggedPrereqIds = new Set<string>();

  for (const [prereqId, blockedMap] of prereqBlockMap.entries()) {
    const prereqNode = byId.get(prereqId);
    if (!prereqNode) continue;
    flaggedPrereqIds.add(prereqId);
    const blockedConcepts = Array.from(blockedMap.values());
    const blockedNames = blockedConcepts.map((c) => c.name).slice(0, 2).join(', ');
    const extraCount = blockedConcepts.length > 2 ? ` +${blockedConcepts.length - 2} more` : '';

    gaps.push({
      id: `gap-prereq-${prereqId}`,
      prerequisiteConcept: prereqNode,
      blockedConcepts,
      gapType: 'prerequisite_gap',
      severity: 'high',
      reason: `Strengthen "${prereqNode.name}" (${prereqNode.mastery}% mastery) before advancing to ${blockedNames}${extraCount}.`,
    });
  }

  // Direct revision gaps for concepts not already flagged as prerequisite blockers
  for (const concept of concepts) {
    if (flaggedPrereqIds.has(concept.id)) continue;
    if (
      concept.status === 'needs_revision' ||
      weakInAssessments.has(concept.id) ||
      (concept.practiceCount > 0 && concept.mastery < 60)
    ) {
      gaps.push({
        id: `gap-rev-${concept.id}`,
        prerequisiteConcept: concept,
        blockedConcepts: [],
        gapType: 'revision_gap',
        severity: weakInAssessments.has(concept.id) ? 'high' : 'medium',
        reason: `"${concept.name}" shows ${concept.mastery}% mastery and needs targeted review to retain fluency.`,
      });
    }
  }

  // Sort high severity first, then more blocked downstream concepts, then lowest mastery
  gaps.sort((a, b) => {
    if (a.severity !== b.severity) return a.severity === 'high' ? -1 : 1;
    if (b.blockedConcepts.length !== a.blockedConcepts.length) {
      return b.blockedConcepts.length - a.blockedConcepts.length;
    }
    return a.prerequisiteConcept.mastery - b.prerequisiteConcept.mastery;
  });

  return gaps;
}

/**
 * Generates an ordered, personalized learning path for a single subject
 * honoring prerequisite dependencies and detected concept gaps.
 */
export function generateLearningPath(
  concepts: ConceptNode[],
  assessments: AssessmentRecord[] = []
): LearningPathStep[] {
  if (concepts.length === 0) return [];

  const byId = new Map<string, ConceptNode>();
  for (const c of concepts) byId.set(c.id, c);

  const gaps = detectConceptGaps(concepts, assessments);
  const gapIds = new Set(gaps.map((g) => g.prerequisiteConcept.id));

  // Topological sort (Kahn's algorithm) with priority ordering
  const inDegree = new Map<string, number>();
  const dependents = new Map<string, string[]>();

  for (const c of concepts) {
    inDegree.set(c.id, 0);
    dependents.set(c.id, []);
  }

  for (const c of concepts) {
    for (const prereqId of c.prerequisites) {
      if (byId.has(prereqId) && prereqId !== c.id) {
        inDegree.set(c.id, (inDegree.get(c.id) ?? 0) + 1);
        dependents.get(prereqId)!.push(c.id);
      }
    }
  }

  const difficultyRank: Record<ConceptNode['difficulty'], number> = {
    foundational: 0,
    intermediate: 1,
    advanced: 2,
  };

  function priorityScore(c: ConceptNode): number {
    // Lower score comes earlier
    if (gapIds.has(c.id)) return -100 + c.mastery;
    if (c.status === 'mastered') return 300 + difficultyRank[c.difficulty] * 10;
    if (c.status === 'needs_revision') return 10 + c.mastery;
    if (c.status === 'in_progress') return 50 + c.mastery;
    return 120 + difficultyRank[c.difficulty] * 20;
  }

  const queue: ConceptNode[] = concepts
    .filter((c) => (inDegree.get(c.id) ?? 0) === 0)
    .sort((a, b) => priorityScore(a) - priorityScore(b));

  const ordered: ConceptNode[] = [];
  const visited = new Set<string>();

  while (queue.length > 0) {
    queue.sort((a, b) => priorityScore(a) - priorityScore(b));
    const current = queue.shift()!;
    if (visited.has(current.id)) continue;
    visited.add(current.id);
    ordered.push(current);

    for (const depId of dependents.get(current.id) ?? []) {
      const nextDegree = (inDegree.get(depId) ?? 1) - 1;
      inDegree.set(depId, nextDegree);
      if (nextDegree <= 0 && !visited.has(depId)) {
        const depNode = byId.get(depId);
        if (depNode) queue.push(depNode);
      }
    }
  }

  // Fallback for any disconnected cycles
  for (const c of concepts) {
    if (!visited.has(c.id)) {
      ordered.push(c);
    }
  }

  return ordered.map((concept, idx) => {
    const prereqNodes = concept.prerequisites
      .map((id) => byId.get(id))
      .filter((n): n is ConceptNode => Boolean(n));

    const allPrereqsReady = prereqNodes.every((p) => p.mastery >= PREREQ_GAP_THRESHOLD);

    let stepType: LearningPathStep['stepType'] = 'learn_core';
    let reason = `Build core understanding in ${concept.topic}.`;

    if (gapIds.has(concept.id)) {
      stepType = 'fix_gap';
      const gap = gaps.find((g) => g.prerequisiteConcept.id === concept.id);
      reason = gap?.reason ?? `Close prerequisite gap in "${concept.name}".`;
    } else if (concept.status === 'needs_revision') {
      stepType = 'revise';
      reason = `Review key ideas and solve a quick check to raise mastery above ${MASTERY_THRESHOLD}%.`;
    } else if (concept.difficulty === 'advanced') {
      stepType = 'advance';
      reason = allPrereqsReady
        ? 'Prerequisites satisfied — ready for deeper synthesis and application.'
        : 'Complete prerequisite concepts first for smoother mastery.';
    } else if (concept.status === 'mastered') {
      stepType = 'revise';
      reason = 'Mastered — keep fresh via periodic spaced revision.';
    }

    return {
      order: idx + 1,
      concept,
      stepType,
      reason,
      prerequisiteNames: prereqNodes.map((p) => p.name),
      isUnlocked: allPrereqsReady,
    };
  });
}

/**
 * Generates a spaced-repetition revision schedule for a subject.
 */
export function generateRevisionSchedule(
  concepts: ConceptNode[],
  nowIso: string = new Date().toISOString()
): RevisionItem[] {
  const nowMs = new Date(nowIso).getTime();
  const dayMs = 24 * 60 * 60 * 1000;

  const items: RevisionItem[] = [];

  for (const concept of concepts) {
    if (concept.status === 'not_started' && concept.practiceCount === 0) {
      continue;
    }

    let dueMs: number;
    if (concept.nextRevisionAt) {
      dueMs = new Date(concept.nextRevisionAt).getTime();
    } else {
      const intervalDays =
        concept.mastery >= 85 ? 7 : concept.mastery >= 65 ? 3 : 1;
      const baseMs = concept.lastReviewedAt
        ? new Date(concept.lastReviewedAt).getTime()
        : nowMs - dayMs;
      dueMs = baseMs + intervalDays * dayMs;
    }

    const diffDays = Math.ceil((dueMs - nowMs) / dayMs);
    let urgency: RevisionItem['urgency'] = 'upcoming';
    let dueLabel = `In ${diffDays}d`;

    if (concept.status === 'needs_revision' || diffDays < 0) {
      urgency = 'overdue';
      dueLabel = diffDays < 0 ? `${Math.abs(diffDays)}d overdue` : 'Needs revision';
    } else if (diffDays === 0) {
      urgency = 'due_today';
      dueLabel = 'Due today';
    }

    items.push({
      concept,
      dueLabel,
      urgency,
      daysUntilDue: diffDays,
    });
  }

  const urgencyRank: Record<RevisionItem['urgency'], number> = {
    overdue: 0,
    due_today: 1,
    upcoming: 2,
  };

  items.sort((a, b) => {
    if (a.urgency !== b.urgency) return urgencyRank[a.urgency] - urgencyRank[b.urgency];
    return a.daysUntilDue - b.daysUntilDue;
  });

  return items;
}

/**
 * Computes normalized summary metrics and next recommended activity for any subject.
 */
export function computeSubjectMetrics(subject: Subject): SubjectSummaryMetrics {
  const concepts = subject.concepts;
  const total = concepts.length;
  const progressPercent =
    total === 0
      ? 0
      : Math.round(
          concepts.reduce((sum, c) => sum + Math.max(0, Math.min(100, c.mastery)), 0) / total
        );

  const masteredCount = concepts.filter((c) => c.status === 'mastered').length;
  const revisionCount = concepts.filter((c) => c.status === 'needs_revision').length;
  const inProgressCount = concepts.filter((c) => c.status === 'in_progress').length;
  const notStartedCount = concepts.filter((c) => c.status === 'not_started').length;

  const gaps = detectConceptGaps(concepts, subject.assessments);
  const completedAssessments = subject.assessments
    .filter((a) => typeof a.scorePercent === 'number')
    .sort((a, b) => (b.completedAt ?? b.createdAt).localeCompare(a.completedAt ?? a.createdAt));
  const latestAssessment = completedAssessments[0];

  let nextRecommendedActivity: SubjectSummaryMetrics['nextRecommendedActivity'];

  if (total === 0) {
    nextRecommendedActivity = {
      label: 'Upload Study Material',
      detail: `Add notes or a PDF to map chapters and concepts for ${subject.name}.`,
      actionType: 'upload',
    };
  } else if (gaps.length > 0) {
    const topGap = gaps[0];
    nextRecommendedActivity = {
      label: `Bridge Gap: ${topGap.prerequisiteConcept.name}`,
      detail: topGap.reason,
      actionType: 'tutor',
      conceptId: topGap.prerequisiteConcept.id,
    };
  } else {
    const nextPath = generateLearningPath(concepts, subject.assessments).find(
      (s) => s.concept.status !== 'mastered'
    );
    if (nextPath) {
      nextRecommendedActivity = {
        label: `Study: ${nextPath.concept.name}`,
        detail: nextPath.reason,
        actionType: 'tutor',
        conceptId: nextPath.concept.id,
      };
    } else {
      nextRecommendedActivity = {
        label: 'Take Mastery Assessment',
        detail: `All ${total} concepts mastered — run a comprehensive review quiz.`,
        actionType: 'assessment',
      };
    }
  }

  return {
    subjectId: subject.id,
    progressPercent,
    masteredCount,
    revisionCount,
    inProgressCount,
    notStartedCount,
    gapCount: gaps.length,
    latestAssessment,
    nextRecommendedActivity,
  };
}

/**
 * Updates concept mastery after an assessment submission and computes next spaced-repetition date.
 */
export function applyAssessmentResultsToConcepts(
  concepts: ConceptNode[],
  questionResults: Array<{ conceptId: string; isCorrect: boolean }>,
  nowIso: string = new Date().toISOString()
): { updatedConcepts: ConceptNode[]; weakConceptIds: string[]; scorePercent: number } {
  const statsByConcept = new Map<string, { correct: number; total: number }>();
  let totalCorrect = 0;

  for (const r of questionResults) {
    if (r.isCorrect) totalCorrect += 1;
    const prev = statsByConcept.get(r.conceptId) ?? { correct: 0, total: 0 };
    statsByConcept.set(r.conceptId, {
      correct: prev.correct + (r.isCorrect ? 1 : 0),
      total: prev.total + 1,
    });
  }

  const scorePercent =
    questionResults.length === 0
      ? 0
      : Math.round((totalCorrect / questionResults.length) * 100);

  const weakConceptIds: string[] = [];
  const nowMs = new Date(nowIso).getTime();
  const dayMs = 24 * 60 * 60 * 1000;

  const updatedConcepts = concepts.map((concept) => {
    const stat = statsByConcept.get(concept.id);
    if (!stat) return concept;

    const accuracy = stat.correct / stat.total;
    const delta = accuracy >= 0.8 ? 18 : accuracy >= 0.5 ? 5 : -15;
    const newMastery = Math.max(10, Math.min(100, concept.mastery + delta));

    if (accuracy < 0.7) {
      weakConceptIds.push(concept.id);
    }

    let nextStatus: ConceptNode['status'] = 'in_progress';
    if (newMastery >= MASTERY_THRESHOLD && accuracy >= 0.7) {
      nextStatus = 'mastered';
    } else if (accuracy < 0.5 || newMastery < 55) {
      nextStatus = 'needs_revision';
    }

    const intervalDays = nextStatus === 'mastered' ? 7 : nextStatus === 'needs_revision' ? 1 : 3;

    return {
      ...concept,
      mastery: newMastery,
      status: nextStatus,
      practiceCount: concept.practiceCount + 1,
      lastReviewedAt: nowIso,
      nextRevisionAt: new Date(nowMs + intervalDays * dayMs).toISOString(),
    };
  });

  return { updatedConcepts, weakConceptIds, scorePercent };
}

export interface PositionedGraphNode {
  concept: ConceptNode;
  layer: number;
  x: number;
  y: number;
}

/**
 * Computes layered DAG coordinates for a subject's isolated knowledge graph.
 */
export function computeGraphLayout(concepts: ConceptNode[]): {
  nodes: PositionedGraphNode[];
  width: number;
  height: number;
} {
  if (concepts.length === 0) {
    return { nodes: [], width: 800, height: 420 };
  }

  const byId = new Map<string, ConceptNode>();
  for (const c of concepts) byId.set(c.id, c);

  const layerCache = new Map<string, number>();

  function getLayer(id: string, visiting = new Set<string>()): number {
    if (layerCache.has(id)) return layerCache.get(id)!;
    if (visiting.has(id)) return 0; // guard cycles
    visiting.add(id);

    const node = byId.get(id);
    if (!node || node.prerequisites.length === 0) {
      layerCache.set(id, 0);
      return 0;
    }

    let maxPrereqLayer = -1;
    for (const prereqId of node.prerequisites) {
      if (byId.has(prereqId) && prereqId !== id) {
        maxPrereqLayer = Math.max(maxPrereqLayer, getLayer(prereqId, visiting));
      }
    }

    const layer = maxPrereqLayer + 1;
    layerCache.set(id, layer);
    return layer;
  }

  const byLayer = new Map<number, ConceptNode[]>();
  let maxLayer = 0;

  for (const c of concepts) {
    const layer = getLayer(c.id);
    maxLayer = Math.max(maxLayer, layer);
    if (!byLayer.has(layer)) byLayer.set(layer, []);
    byLayer.get(layer)!.push(c);
  }

  const columnWidth = 225;
  const rowHeight = 118;
  const paddingX = 112;
  const paddingY = 76;

  let maxRows = 1;
  for (const list of byLayer.values()) {
    maxRows = Math.max(maxRows, list.length);
  }

  const width = Math.max(760, maxLayer * columnWidth + paddingX * 2);
  const height = Math.max(400, maxRows * rowHeight + paddingY * 2);

  const positioned: PositionedGraphNode[] = [];

  for (let layer = 0; layer <= maxLayer; layer++) {
    const group = byLayer.get(layer) ?? [];
    const totalHeight = (group.length - 1) * rowHeight;
    const startY = height / 2 - totalHeight / 2;
    const x = paddingX + layer * columnWidth;

    group.forEach((concept, idx) => {
      positioned.push({
        concept,
        layer,
        x,
        y: startY + idx * rowHeight,
      });
    });
  }

  return { nodes: positioned, width, height };
}

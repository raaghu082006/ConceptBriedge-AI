import { inferPedagogyForSubject } from '../data/subjectCatalog';
import { STARTER_SUBJECTS } from '../data/starterSubjects';
import type {
  Chapter,
  ConceptNode,
  DetectedMaterialAnalysis,
  StudyMaterial,
  Subject,
} from '../types/learning';

const STORAGE_KEY = 'conceptbridge_universal_subjects_v1';
const ACTIVE_SUBJECT_KEY = 'conceptbridge_active_subject_v1';

export function loadStoredSubjects(): Subject[] {
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY);
    if (!raw) return STARTER_SUBJECTS;
    const parsed = JSON.parse(raw);
    if (Array.isArray(parsed) && parsed.length > 0) {
      return (parsed as Subject[]).map((s) => ({
        ...s,
        materials: Array.isArray(s.materials) ? s.materials : [],
        chapters: Array.isArray(s.chapters) ? s.chapters : [],
        concepts: Array.isArray(s.concepts) ? s.concepts : [],
        assessments: Array.isArray(s.assessments) ? s.assessments : [],
        conversations: Array.isArray(s.conversations)
          ? s.conversations.map((m) => ({
              ...m,
              content: typeof m?.content === 'string' ? m.content : String(m?.content ?? ''),
              mode: m?.mode ?? 'explain',
            }))
          : [],
      }));
    }
    return STARTER_SUBJECTS;
  } catch {
    return STARTER_SUBJECTS;
  }
}

export function saveStoredSubjects(subjects: Subject[]): void {
  try {
    window.localStorage.setItem(STORAGE_KEY, JSON.stringify(subjects));
  } catch {
    // Ignore storage quota errors silently
  }
}

export function loadActiveSubjectId(subjects: Subject[]): string {
  try {
    const stored = window.localStorage.getItem(ACTIVE_SUBJECT_KEY);
    if (stored && subjects.some((s) => s.id === stored)) {
      return stored;
    }
  } catch {
    // ignore
  }
  return subjects[0]?.id ?? '';
}

export function saveActiveSubjectId(subjectId: string): void {
  try {
    window.localStorage.setItem(ACTIVE_SUBJECT_KEY, subjectId);
  } catch {
    // ignore
  }
}

export function createNewSubject(params: {
  name: string;
  category: string;
  level?: string;
  description?: string;
  pedagogyFocus?: string;
}): Subject {
  const now = new Date().toISOString();
  const cleanName = params.name.trim();
  const cleanCategory = params.category.trim() || 'Independent Learning';
  const id = `subj-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`;

  return {
    id,
    name: cleanName,
    category: cleanCategory,
    level: params.level?.trim() || 'Undergraduate / Self-Paced',
    description:
      params.description?.trim() ||
      `Personalized study workspace, concept map, and adaptive assessments for ${cleanName}.`,
    pedagogyFocus:
      params.pedagogyFocus?.trim() || inferPedagogyForSubject(cleanName, cleanCategory),
    createdAt: now,
    updatedAt: now,
    materials: [],
    chapters: [],
    concepts: [],
    conversations: [],
    assessments: [],
  };
}

export function applyDetectedMaterialToSubject(
  targetSubject: Subject,
  fileName: string,
  mimeType: string,
  rawExcerpt: string,
  analysis: DetectedMaterialAnalysis
): Subject {
  const now = new Date().toISOString();
  const materialId = `mat-${Date.now()}`;
  const startOrder = targetSubject.chapters.length + 1;

  const newChapters: Chapter[] = [];
  const chapterIdByTitle = new Map<string, string>();

  for (const existing of targetSubject.chapters) {
    chapterIdByTitle.set(existing.title.toLowerCase(), existing.id);
  }

  analysis.chapters.forEach((ch, idx) => {
    const key = ch.title.trim().toLowerCase();
    if (!chapterIdByTitle.has(key)) {
      const chId = `ch-${Date.now()}-${idx}`;
      chapterIdByTitle.set(key, chId);
      newChapters.push({
        id: chId,
        title: ch.title.trim(),
        order: startOrder + newChapters.length,
        topics: ch.topics,
        materialId,
      });
    }
  });

  // Map tempIds to permanent unique concept IDs
  const tempToRealId = new Map<string, string>();
  analysis.concepts.forEach((c, idx) => {
    tempToRealId.set(c.tempId, `concept-${Date.now()}-${idx}`);
  });

  const existingByName = new Map<string, ConceptNode>();
  for (const existing of targetSubject.concepts) {
    existingByName.set(existing.name.trim().toLowerCase(), existing);
  }

  const newConcepts: ConceptNode[] = [];
  for (const c of analysis.concepts) {
    const normalizedName = c.name.trim().toLowerCase();
    if (existingByName.has(normalizedName)) {
      // Reuse existing concept ID in map so prerequisites still resolve cleanly
      tempToRealId.set(c.tempId, existingByName.get(normalizedName)!.id);
      continue;
    }

    const realId = tempToRealId.get(c.tempId)!;
    const chapterId = chapterIdByTitle.get((c.chapterTitle ?? '').trim().toLowerCase());
    const validDiff =
      c.difficulty === 'foundational' || c.difficulty === 'intermediate' || c.difficulty === 'advanced'
        ? c.difficulty
        : 'intermediate';

    const prereqs = (c.prerequisiteTempIds ?? [])
      .map((tid) => tempToRealId.get(tid))
      .filter((id): id is string => Boolean(id) && id !== realId);

    const related = (c.relatedTempIds ?? [])
      .map((tid) => tempToRealId.get(tid))
      .filter((id): id is string => Boolean(id) && id !== realId);

    newConcepts.push({
      id: realId,
      name: c.name.trim(),
      chapterId,
      topic: c.topic?.trim() || targetSubject.name,
      summary: c.summary?.trim() || `Core concept in ${targetSubject.name}.`,
      difficulty: validDiff,
      mastery: 25,
      status: 'not_started',
      prerequisites: prereqs,
      relatedConcepts: related,
      practiceCount: 0,
    });
  }

  const newMaterial: StudyMaterial = {
    id: materialId,
    title: fileName.replace(/\.[^/.]+$/, '').replace(/[_-]+/g, ' '),
    fileName,
    mimeType,
    summary: analysis.documentSummary,
    rawExcerpt: rawExcerpt.slice(0, 1000),
    chaptersDetected: analysis.chapters.map((c) => c.title),
    uploadedAt: now,
  };

  return {
    ...targetSubject,
    pedagogyFocus: targetSubject.pedagogyFocus || analysis.pedagogyFocus,
    updatedAt: now,
    materials: [newMaterial, ...targetSubject.materials],
    chapters: [...targetSubject.chapters, ...newChapters],
    concepts: [...targetSubject.concepts, ...newConcepts],
  };
}

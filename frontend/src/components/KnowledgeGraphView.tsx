import {
  AlertTriangle,
  ArrowRight,
  BookOpen,
  Box,
  CheckCircle2,
  ClipboardCheck,
  Filter,
  Network,
  Plus,
  Search,
  Sparkles,
  Upload,
} from 'lucide-react';
import { lazy, Suspense, useEffect, useMemo, useState } from 'react';
import type { ConceptNode, DifficultyLevel, Subject } from '../types/learning';
import { computeGraphLayout, detectConceptGaps } from '../utils/learningEngine';
import { isWebGLAvailable } from '../utils/threeUtils';
import { getKnowledgeNodePalette, type ThemeMode } from '../utils/uiPreferences';
import type { AppSection } from './TopBar';

const KnowledgeGraph3D = lazy(() => import('./three/KnowledgeGraph3D'));

interface KnowledgeGraphViewProps {
  subjects: Subject[];
  activeSubjectId: string;
  theme: ThemeMode;
  reducedMotion: boolean;
  onChangeSubject: (subjectId: string) => void;
  onUpdateConceptMastery: (
    subjectId: string,
    conceptId: string,
    mastery: number,
    status: ConceptNode['status']
  ) => void;
  onAddConcept: (
    subjectId: string,
    concept: {
      name: string;
      topic: string;
      summary: string;
      difficulty: DifficultyLevel;
      prerequisites: string[];
    }
  ) => void;
  onStudyConcept: (subjectId: string, conceptId: string) => void;
  onPracticeConcept: (subjectId: string, conceptId: string) => void;
  onNavigate: (section: AppSection) => void;
}

export function KnowledgeGraphView({
  subjects,
  activeSubjectId,
  theme,
  reducedMotion,
  onChangeSubject,
  onUpdateConceptMastery,
  onAddConcept,
  onStudyConcept,
  onPracticeConcept,
  onNavigate,
}: KnowledgeGraphViewProps) {
  const activeSubject = subjects.find((s) => s.id === activeSubjectId) ?? subjects[0];

  const [viewMode, setViewMode] = useState<'3d' | '2d'>(() =>
    isWebGLAvailable() ? '3d' : '2d'
  );
  const [chapterFilterId, setChapterFilterId] = useState<string>('ALL');
  const [searchQuery, setSearchQuery] = useState<string>('');
  const [selectedConceptId, setSelectedConceptId] = useState<string>('');
  const [showAddForm, setShowAddForm] = useState(false);
  const [newName, setNewName] = useState('');
  const [newTopic, setNewTopic] = useState('');
  const [newSummary, setNewSummary] = useState('');
  const [newDifficulty, setNewDifficulty] = useState<DifficultyLevel>('intermediate');
  const [newPrereqs, setNewPrereqs] = useState<string[]>([]);

  useEffect(() => {
    setChapterFilterId('ALL');
    setSearchQuery('');
  }, [activeSubject?.id]);

  const filteredConcepts = useMemo(() => {
    if (!activeSubject) return [];
    const q = searchQuery.trim().toLowerCase();
    return activeSubject.concepts.filter((c) => {
      const matchesChapter =
        chapterFilterId === 'ALL' || String(c.chapterId || '') === chapterFilterId;
      const matchesSearch =
        !q ||
        c.name.toLowerCase().includes(q) ||
        c.topic.toLowerCase().includes(q) ||
        c.summary.toLowerCase().includes(q);
      return matchesChapter && matchesSearch;
    });
  }, [activeSubject, chapterFilterId, searchQuery]);

  useEffect(() => {
    if (filteredConcepts.length > 0) {
      const stillValid = filteredConcepts.some((c) => c.id === selectedConceptId);
      if (!stillValid) setSelectedConceptId(filteredConcepts[0].id);
    } else {
      setSelectedConceptId('');
    }
  }, [filteredConcepts, selectedConceptId]);

  const gaps = useMemo(
    () =>
      activeSubject
        ? detectConceptGaps(activeSubject.concepts, activeSubject.assessments)
        : [],
    [activeSubject]
  );

  const gapByConceptId = useMemo(() => {
    const map = new Map<string, (typeof gaps)[number]>();
    for (const g of gaps) map.set(g.prerequisiteConcept.id, g);
    return map;
  }, [gaps]);

  const layout = useMemo(
    () => computeGraphLayout(filteredConcepts),
    [filteredConcepts]
  );

  const nodeById = useMemo(() => {
    const map = new Map<string, (typeof layout.nodes)[number]>();
    for (const n of layout.nodes) map.set(n.concept.id, n);
    return map;
  }, [layout]);

  const edges = useMemo(() => {
    const pairs: Array<{ from: string; to: string }> = [];
    for (const c of filteredConcepts) {
      for (const pid of c.prerequisites) {
        if (nodeById.has(pid) && nodeById.has(c.id)) {
          pairs.push({ from: pid, to: c.id });
        }
      }
    }
    return pairs;
  }, [filteredConcepts, nodeById]);

  const selectedConcept = activeSubject?.concepts.find((c) => c.id === selectedConceptId);

  if (!activeSubject) {
    return (
      <div className="cb-steel-card rounded-2xl p-10 text-center text-sm text-slate-600 dark:text-[#A3ADBA]">
        Add or upload a subject first to inspect its 3D Knowledge Graph.
      </div>
    );
  }

  function handleCreateConcept(e: React.FormEvent) {
    e.preventDefault();
    if (!newName.trim()) return;
    onAddConcept(activeSubject.id, {
      name: newName.trim(),
      topic: newTopic.trim() || activeSubject.name,
      summary: newSummary.trim() || `Core concept in ${activeSubject.name}.`,
      difficulty: newDifficulty,
      prerequisites: newPrereqs,
    });
    setNewName('');
    setNewTopic('');
    setNewSummary('');
    setNewPrereqs([]);
    setShowAddForm(false);
  }

  const chapterMap = new Map(activeSubject.chapters.map((ch) => [ch.id, ch]));
  const selectedChapter =
    selectedConcept?.chapterId ? chapterMap.get(selectedConcept.chapterId) : undefined;
  const linkedMaterial = selectedChapter?.materialId
    ? activeSubject.materials.find((m) => m.id === selectedChapter.materialId)
    : activeSubject.materials[0];

  const selectedGap = selectedConcept ? gapByConceptId.get(selectedConcept.id) : undefined;
  const selectedPalette = selectedConcept
    ? getKnowledgeNodePalette(
        selectedConcept.status,
        selectedGap?.gapType === 'prerequisite_gap',
        selectedConcept.mastery
      )
    : null;

  const isDark = theme === 'dark';
  const nodeW = 184;
  const nodeH = 74;

  return (
    <div className="space-y-6">
      {/* Header & Filters */}
      <div className="flex flex-col xl:flex-row xl:items-center justify-between gap-4 border-b border-slate-200 dark:border-[#394553] pb-5">
        <div>
          <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-500 dark:text-[#A8B5C4]">
            Interactive Prerequisite &amp; Dependency Network
          </p>
          <h1 className="font-display text-2xl sm:text-3xl font-bold text-slate-900 dark:text-[#F0F3F6] mt-0.5">
            Knowledge Graph
          </h1>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          <div className="relative">
            <Search className="w-3.5 h-3.5 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
            <input
              type="text"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="Search concepts..."
              aria-label="Search concepts in graph"
              className="pl-8 pr-3 py-1.5 text-xs bg-white dark:bg-[#20262E] border border-slate-300 dark:border-[#394553] text-slate-900 dark:text-[#F0F3F6] rounded-lg w-44"
            />
          </div>

          <select
            aria-label="Select subject for knowledge graph"
            value={activeSubject.id}
            onChange={(e) => onChangeSubject(e.target.value)}
            className="px-3 py-1.5 text-xs bg-white dark:bg-[#20262E] border border-slate-300 dark:border-[#394553] text-slate-900 dark:text-[#F0F3F6] rounded-lg"
          >
            {subjects.map((s) => (
              <option key={s.id} value={s.id}>
                {s.name}
              </option>
            ))}
          </select>

          <div className="inline-flex items-center gap-1">
            <Filter className="w-3.5 h-3.5 text-slate-500 dark:text-[#A3ADBA]" />
            <select
              aria-label="Filter by chapter"
              value={chapterFilterId}
              onChange={(e) => setChapterFilterId(e.target.value)}
              className="px-3 py-1.5 text-xs bg-white dark:bg-[#20262E] border border-slate-300 dark:border-[#394553] text-slate-900 dark:text-[#F0F3F6] rounded-lg"
            >
              <option value="ALL">All Chapters ({activeSubject.chapters.length})</option>
              {activeSubject.chapters.map((ch) => (
                <option key={ch.id} value={ch.id}>
                  {ch.title}
                </option>
              ))}
            </select>
          </div>

          <div className="inline-flex rounded-lg border border-slate-300 dark:border-[#394553] bg-white dark:bg-[#20262E] p-0.5">
            <button
              type="button"
              onClick={() => setViewMode('3d')}
              className={`inline-flex items-center gap-1 px-2.5 py-1 text-xs font-semibold rounded-md ${
                viewMode === '3d'
                  ? 'bg-slate-900 dark:bg-[#536273] text-white'
                  : 'text-slate-600 dark:text-[#A3ADBA]'
              }`}
            >
              <Box className="w-3.5 h-3.5" />
              <span>3D</span>
            </button>
            <button
              type="button"
              onClick={() => setViewMode('2d')}
              className={`inline-flex items-center gap-1 px-2.5 py-1 text-xs font-semibold rounded-md ${
                viewMode === '2d'
                  ? 'bg-slate-900 dark:bg-[#536273] text-white'
                  : 'text-slate-600 dark:text-[#A3ADBA]'
              }`}
            >
              <Network className="w-3.5 h-3.5" />
              <span>2D</span>
            </button>
          </div>

          <button
            type="button"
            onClick={() => setShowAddForm((prev) => !prev)}
            className="inline-flex items-center gap-1 px-3 py-1.5 text-xs font-semibold rounded-lg bg-slate-900 dark:bg-[#536273] text-white"
          >
            <Plus className="w-3.5 h-3.5" />
            <span>Add Concept</span>
          </button>
        </div>
      </div>

      {/* Add Concept Form */}
      {showAddForm && (
        <form onSubmit={handleCreateConcept} className="cb-steel-card rounded-2xl p-5 space-y-4">
          <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
            <input
              type="text"
              required
              value={newName}
              onChange={(e) => setNewName(e.target.value)}
              placeholder="Concept name..."
              className="px-3 py-2 text-xs rounded-lg bg-slate-50 dark:bg-[#171B21] border border-slate-300 dark:border-[#394553] text-slate-900 dark:text-[#F0F3F6]"
            />
            <input
              type="text"
              value={newTopic}
              onChange={(e) => setNewTopic(e.target.value)}
              placeholder="Topic / chapter tag..."
              className="px-3 py-2 text-xs rounded-lg bg-slate-50 dark:bg-[#171B21] border border-slate-300 dark:border-[#394553] text-slate-900 dark:text-[#F0F3F6]"
            />
            <select
              value={newDifficulty}
              onChange={(e) => setNewDifficulty(e.target.value as DifficultyLevel)}
              className="px-3 py-2 text-xs rounded-lg bg-slate-50 dark:bg-[#171B21] border border-slate-300 dark:border-[#394553] text-slate-900 dark:text-[#F0F3F6]"
            >
              <option value="foundational">Foundational</option>
              <option value="intermediate">Intermediate</option>
              <option value="advanced">Advanced</option>
            </select>
          </div>
          <input
            type="text"
            value={newSummary}
            onChange={(e) => setNewSummary(e.target.value)}
            placeholder="Concise definition..."
            className="w-full px-3 py-2 text-xs rounded-lg bg-slate-50 dark:bg-[#171B21] border border-slate-300 dark:border-[#394553] text-slate-900 dark:text-[#F0F3F6]"
          />
          {activeSubject.concepts.length > 0 && (
            <div className="flex flex-wrap gap-1.5">
              {activeSubject.concepts.map((c) => {
                const checked = newPrereqs.includes(c.id);
                return (
                  <button
                    key={c.id}
                    type="button"
                    onClick={() =>
                      setNewPrereqs((p) => (checked ? p.filter((x) => x !== c.id) : [...p, c.id]))
                    }
                    className={`px-2.5 py-1 rounded text-[11px] border ${
                      checked
                        ? 'bg-slate-900 dark:bg-[#536273] text-white border-slate-700'
                        : 'bg-slate-50 dark:bg-[#171B21] text-slate-600 dark:text-[#A3ADBA] border-slate-300 dark:border-[#394553]'
                    }`}
                  >
                    Prereq: {c.name}
                  </button>
                );
              })}
            </div>
          )}
          <div className="flex justify-end gap-2">
            <button
              type="button"
              onClick={() => setShowAddForm(false)}
              className="px-3 py-1.5 text-xs rounded-lg border border-slate-300 dark:border-[#394553] text-slate-600 dark:text-[#A3ADBA]"
            >
              Cancel
            </button>
            <button
              type="submit"
              className="px-4 py-1.5 text-xs font-semibold rounded-lg bg-slate-900 dark:bg-[#536273] text-white"
            >
              Save Concept
            </button>
          </div>
        </form>
      )}

      {/* Legend */}
      <div className="flex flex-wrap items-center gap-4 text-xs text-slate-600 dark:text-[#A3ADBA]">
        <span className="inline-flex items-center gap-1.5">
          <span className="w-2.5 h-2.5 rounded-full bg-[#10B981]" /> Mastered
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className="w-2.5 h-2.5 rounded-full bg-[#38BDF8]" /> Learning
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className="w-2.5 h-2.5 rounded-full bg-[#F59E0B]" /> Needs Revision
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className="w-2.5 h-2.5 rounded-full bg-[#94A3B8]" /> Not Started
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className="w-2.5 h-2.5 rounded-full bg-[#EF4444]" /> Prerequisite Gap Blocker
        </span>
      </div>

      {/* Main Graph + Inspector Grid */}
      {filteredConcepts.length === 0 ? (
        <div className="cb-steel-card rounded-2xl p-12 text-center space-y-3">
          <p className="text-sm font-medium text-slate-800 dark:text-[#F0F3F6]">
            No concepts match this filter in {activeSubject.name}.
          </p>
          <button
            type="button"
            onClick={() => onNavigate('upload')}
            className="inline-flex items-center gap-2 px-4 py-2 text-xs font-semibold rounded-xl bg-slate-900 dark:bg-[#536273] text-white"
          >
            <Upload className="w-4 h-4" />
            <span>Upload Study Material</span>
          </button>
        </div>
      ) : (
        <div className="grid grid-cols-1 xl:grid-cols-12 gap-6 items-start">
          {/* 3D / 2D Canvas */}
          <div className="xl:col-span-8 cb-steel-card rounded-2xl p-4 overflow-hidden">
            {viewMode === '3d' ? (
              <Suspense
                fallback={
                  <div className="h-[460px] flex items-center justify-center text-xs text-slate-500 dark:text-[#A3ADBA]">
                    Initializing 3D knowledge network...
                  </div>
                }
              >
                <KnowledgeGraph3D
                  subjectName={activeSubject.name}
                  concepts={filteredConcepts}
                  gaps={gaps}
                  selectedConceptId={selectedConceptId}
                  theme={theme}
                  reducedMotion={reducedMotion}
                  onSelectConcept={setSelectedConceptId}
                />
              </Suspense>
            ) : (
              <div className="overflow-auto">
                <svg
                  viewBox={`0 0 ${layout.width} ${layout.height}`}
                  className="w-full h-auto min-w-[600px]"
                  role="img"
                  aria-label="2D concept prerequisite map"
                >
                  <defs>
                    <marker id="kg-arrow" markerWidth="8" markerHeight="8" refX="7" refY="4" orient="auto">
                      <path d="M0,0 L8,4 L0,8 Z" fill={isDark ? '#A8B5C4' : '#536273'} />
                    </marker>
                  </defs>
                  {edges.map((edge, idx) => {
                    const fromNode = nodeById.get(edge.from);
                    const toNode = nodeById.get(edge.to);
                    if (!fromNode || !toNode) return null;
                    const x1 = fromNode.x + nodeW / 2;
                    const y1 = fromNode.y;
                    const x2 = toNode.x - nodeW / 2 - 4;
                    const y2 = toNode.y;
                    const isGap = gapByConceptId.get(edge.from)?.gapType === 'prerequisite_gap';
                    return (
                      <path
                        key={idx}
                        d={`M ${x1} ${y1} C ${(x1 + x2) / 2} ${y1}, ${(x1 + x2) / 2} ${y2}, ${x2} ${y2}`}
                        fill="none"
                        stroke={isGap ? '#EF4444' : isDark ? '#536273' : '#94A3B8'}
                        strokeWidth={isGap ? 2.5 : 1.75}
                        markerEnd="url(#kg-arrow)"
                      />
                    );
                  })}

                  {layout.nodes.map((n) => {
                    const palette = getKnowledgeNodePalette(
                      n.concept.status,
                      gapByConceptId.get(n.concept.id)?.gapType === 'prerequisite_gap',
                      n.concept.mastery
                    );
                    const isSel = n.concept.id === selectedConceptId;
                    return (
                      <g
                        key={n.concept.id}
                        transform={`translate(${n.x - nodeW / 2}, ${n.y - nodeH / 2})`}
                        onClick={() => setSelectedConceptId(n.concept.id)}
                        className="cursor-pointer"
                      >
                        <rect
                          width={nodeW}
                          height={nodeH}
                          rx={12}
                          fill={isDark ? '#20262E' : '#FFFFFF'}
                          stroke={isSel ? (isDark ? '#A8B5C4' : '#171B21') : palette.hex}
                          strokeWidth={isSel ? 2.5 : 1.5}
                        />
                        <text
                          x={14}
                          y={26}
                          fontSize={12}
                          fontWeight={600}
                          fill={isDark ? '#F0F3F6' : '#171B21'}
                        >
                          {n.concept.name.length > 22 ? `${n.concept.name.slice(0, 21)}…` : n.concept.name}
                        </text>
                        <text
                          x={14}
                          y={46}
                          fontSize={10}
                          fill={isDark ? '#A3ADBA' : '#64748B'}
                        >
                          {n.concept.mastery}% · {n.concept.difficulty}
                        </text>
                      </g>
                    );
                  })}
                </svg>
              </div>
            )}
          </div>

          {/* Selected Concept Inspector */}
          <aside className="xl:col-span-4 cb-steel-card rounded-2xl p-5 space-y-4">
            {selectedConcept && selectedPalette ? (
              <>
                <div className="space-y-1.5 border-b border-slate-200 dark:border-[#394553] pb-4">
                  <div className="flex items-center justify-between gap-2">
                    <span
                      className={`px-2 py-0.5 rounded text-[11px] font-semibold border ${selectedPalette.badgeBgClass} ${selectedPalette.badgeTextClass} ${selectedPalette.borderClass}`}
                    >
                      {selectedPalette.label}
                    </span>
                    <span className="font-mono text-xs text-slate-600 dark:text-[#A8B5C4]">
                      {selectedConcept.mastery}% Mastery
                    </span>
                  </div>
                  <h2 className="font-display text-lg font-bold text-slate-900 dark:text-[#F0F3F6]">
                    {selectedConcept.name}
                  </h2>
                  <p className="text-xs text-slate-500 dark:text-[#A3ADBA]">
                    {selectedChapter ? `Chapter: ${selectedChapter.title}` : `Topic: ${selectedConcept.topic}`}
                  </p>
                </div>

                {/* Definition */}
                <div className="space-y-1">
                  <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-500 dark:text-[#A8B5C4]">
                    Concept Definition
                  </div>
                  <p className="text-xs text-slate-700 dark:text-[#F0F3F6] leading-relaxed">
                    {selectedConcept.summary}
                  </p>
                </div>

                {/* Source Material & Page/Slide Citation */}
                <div className="rounded-xl bg-slate-50 dark:bg-[#20262E] border border-slate-200 dark:border-[#394553] p-3 text-xs space-y-1">
                  <div className="font-semibold text-slate-800 dark:text-[#F0F3F6]">
                    Source Reference
                  </div>
                  <div className="text-slate-600 dark:text-[#A3ADBA]">
                    {linkedMaterial
                      ? `${linkedMaterial.fileName} · ${(linkedMaterial.sourceFormat === 'pptx' || linkedMaterial.sourceFormat === 'ppt') ? 'Slide(s)' : 'Page(s)'} ${(selectedConcept.sourcePages && selectedConcept.sourcePages.length > 0 ? selectedConcept.sourcePages : [1]).join(', ')}`
                      : `Page(s): ${(selectedConcept.sourcePages || [1]).join(', ')}`}
                  </div>
                  {selectedConcept.sourceEvidence && selectedConcept.sourceEvidence[0] && (
                    <p className="text-[11px] italic text-slate-500 dark:text-[#8E9BAA] pt-1">
                      &ldquo;{selectedConcept.sourceEvidence[0]}&rdquo;
                    </p>
                  )}
                </div>

                {/* Prerequisites & Related Concepts */}
                {(selectedConcept.prerequisites.length > 0 || selectedConcept.relatedConcepts.length > 0) && (
                  <div className="space-y-2 text-xs">
                    {selectedConcept.prerequisites.length > 0 && (
                      <div>
                        <span className="font-semibold text-slate-700 dark:text-[#A8B5C4]">Prerequisites: </span>
                        <div className="flex flex-wrap gap-1.5 mt-1">
                          {selectedConcept.prerequisites.map((pid) => {
                            const p = activeSubject.concepts.find((x) => x.id === pid);
                            if (!p) return null;
                            return (
                              <button
                                key={pid}
                                type="button"
                                onClick={() => setSelectedConceptId(pid)}
                                className="px-2 py-0.5 rounded bg-slate-100 dark:bg-[#20262E] border border-slate-200 dark:border-[#394553] text-slate-700 dark:text-[#F0F3F6]"
                              >
                                {p.name}
                              </button>
                            );
                          })}
                        </div>
                      </div>
                    )}
                    {selectedConcept.relatedConcepts.length > 0 && (
                      <div>
                        <span className="font-semibold text-slate-700 dark:text-[#A8B5C4]">Related: </span>
                        <div className="flex flex-wrap gap-1.5 mt-1">
                          {selectedConcept.relatedConcepts.map((rid) => {
                            const r = activeSubject.concepts.find((x) => x.id === rid);
                            if (!r) return null;
                            return (
                              <button
                                key={rid}
                                type="button"
                                onClick={() => setSelectedConceptId(rid)}
                                className="px-2 py-0.5 rounded bg-slate-100 dark:bg-[#20262E] border border-slate-200 dark:border-[#394553] text-slate-700 dark:text-[#F0F3F6]"
                              >
                                {r.name}
                              </button>
                            );
                          })}
                        </div>
                      </div>
                    )}
                  </div>
                )}

                {selectedGap && (
                  <div className="p-3 rounded-xl bg-rose-500/10 border border-rose-500/30 text-xs text-rose-700 dark:text-rose-200 flex items-start gap-2">
                    <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5" />
                    <span>{selectedGap.reason}</span>
                  </div>
                )}

                {/* Mastery Quick Adjust */}
                <div className="space-y-1.5">
                  <div className="flex justify-between text-[11px] text-slate-500 dark:text-[#A3ADBA]">
                    <span>Update Mastery</span>
                    <span className="font-mono">{selectedConcept.mastery}%</span>
                  </div>
                  <input
                    type="range"
                    min={0}
                    max={100}
                    value={selectedConcept.mastery}
                    aria-label={`Adjust mastery for ${selectedConcept.name}`}
                    onChange={(e) => {
                      const val = Number(e.target.value);
                      const nextStatus: ConceptNode['status'] =
                        val >= 75 ? 'mastered' : val >= 50 ? 'in_progress' : 'needs_revision';
                      onUpdateConceptMastery(activeSubject.id, selectedConcept.id, val, nextStatus);
                    }}
                    className="w-full accent-slate-800 dark:accent-[#A8B5C4]"
                  />
                </div>

                {/* Open Study Mode / Open Practice Mode */}
                <div className="grid grid-cols-2 gap-2.5 pt-2">
                  <button
                    type="button"
                    onClick={() => onStudyConcept(activeSubject.id, selectedConcept.id)}
                    data-testid="graph-open-study"
                    className="inline-flex items-center justify-center gap-1.5 px-3 py-2.5 rounded-xl text-xs font-semibold bg-slate-900 hover:bg-slate-800 dark:bg-[#A8B5C4] dark:hover:bg-[#F0F3F6] text-white dark:text-[#171B21]"
                  >
                    <BookOpen className="w-3.5 h-3.5" />
                    <span>Study Mode</span>
                    <ArrowRight className="w-3 h-3" />
                  </button>
                  <button
                    type="button"
                    onClick={() => onPracticeConcept(activeSubject.id, selectedConcept.id)}
                    data-testid="graph-open-practice"
                    className="inline-flex items-center justify-center gap-1.5 px-3 py-2.5 rounded-xl text-xs font-semibold bg-white dark:bg-[#20262E] border border-slate-300 dark:border-[#536273] text-slate-800 dark:text-[#F0F3F6]"
                  >
                    <ClipboardCheck className="w-3.5 h-3.5" />
                    <span>Practice</span>
                  </button>
                </div>
              </>
            ) : (
              <div className="py-10 text-center text-xs text-slate-500 dark:text-[#A3ADBA]">
                Click any node in the graph to inspect its definition, sources, and dependencies.
              </div>
            )}
          </aside>
        </div>
      )}
    </div>
  );
}

import {
  ArrowLeft,
  BookOpen,
  Check,
  ClipboardCheck,
  Edit3,
  Eye,
  FileText,
  FolderOpen,
  GitBranch,
  Layers,
  Plus,
  RefreshCw,
  Search,
  Trash2,
  Upload,
  X,
} from 'lucide-react';
import { useRef, useState } from 'react';
import { ACADEMIC_STREAM_CATALOG } from '../data/subjectCatalog';
import type { Subject } from '../types/learning';
import { computeSubjectMetrics } from '../utils/learningEngine';
import { ConfirmDialog } from './ConfirmAndToast';
import { MaterialDetailDrawer } from './MaterialDetailDrawer';
import type { AppSection } from './TopBar';

interface MySubjectsViewProps {
  subjects: Subject[];
  selectedSubjectId?: string;
  onRenameSubject: (subjectId: string, newName: string) => void;
  onChangeCategory: (subjectId: string, newCategory: string) => void;
  onDeleteSubject: (subjectId: string) => void;
  onDeleteMaterial: (subjectId: string, materialId: string) => void;
  onReplaceMaterial: (subjectId: string, materialId: string, file: File) => Promise<void>;
  onReprocessMaterial: (subjectId: string, materialId: string) => Promise<void>;
  onPracticeMaterial?: (subjectId: string, materialId: string) => void;
  onSelectSubject: (
    subjectId: string,
    destination: AppSection,
    subTab?: string,
    conceptId?: string
  ) => void;
  onOpenAddSubject: () => void;
}

export function MySubjectsView({
  subjects,
  selectedSubjectId,
  onRenameSubject,
  onChangeCategory,
  onDeleteSubject,
  onDeleteMaterial,
  onReplaceMaterial,
  onReprocessMaterial,
  onPracticeMaterial,
  onSelectSubject,
  onOpenAddSubject,
}: MySubjectsViewProps) {
  const [searchQuery, setSearchQuery] = useState('');
  const [streamFilter, setStreamFilter] = useState('All');
  const [editingId, setEditingId] = useState<string | null>(null);
  const [renameValue, setRenameValue] = useState('');
  const [openedSubjectId, setOpenedSubjectId] = useState<string | null>(null);
  const [deleteTargetSubject, setDeleteTargetSubject] = useState<Subject | null>(null);
  const [deleteTargetMaterial, setDeleteTargetMaterial] = useState<{
    subjectId: string;
    materialId: string;
    fileName: string;
  } | null>(null);
  const [inspectMaterial, setInspectMaterial] = useState<{
    subjectId: string;
    materialId: string;
  } | null>(null);
  const [busyMaterialId, setBusyMaterialId] = useState<string | null>(null);
  const [materialError, setMaterialError] = useState('');
  const replaceInputRef = useRef<HTMLInputElement>(null);
  const [replaceTargetId, setReplaceTargetId] = useState<string | null>(null);

  const allCategories = Array.from(new Set(subjects.map((s) => s.category)));
  const openedSubject = subjects.find((s) => s.id === (openedSubjectId ?? '')) ?? null;

  const visibleSubjects = subjects.filter((s) => {
    const matchesStream = streamFilter === 'All' || s.category === streamFilter;
    const q = searchQuery.trim().toLowerCase();
    const matchesText =
      !q ||
      s.name.toLowerCase().includes(q) ||
      s.category.toLowerCase().includes(q) ||
      s.description.toLowerCase().includes(q);
    return matchesStream && matchesText;
  });

  function startRename(subject: Subject) {
    setEditingId(subject.id);
    setRenameValue(subject.name);
  }

  function submitRename(subjectId: string) {
    const trimmed = renameValue.trim();
    if (trimmed) onRenameSubject(subjectId, trimmed);
    setEditingId(null);
  }

  // Opened Subject Detail Screen
  if (openedSubject) {
    const metrics = computeSubjectMetrics(openedSubject);
    return (
      <div className="space-y-6" data-testid={`subject-detail-${openedSubject.id}`}>
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 border-b border-slate-200 dark:border-[#394553] pb-5">
          <div className="space-y-1">
            <button
              type="button"
              onClick={() => setOpenedSubjectId(null)}
              className="inline-flex items-center gap-1.5 text-xs font-medium text-slate-600 dark:text-[#A8B5C4] hover:text-slate-950 dark:hover:text-white mb-1"
            >
              <ArrowLeft className="w-3.5 h-3.5" />
              <span>Back to My Subjects</span>
            </button>
            <h1 className="font-display text-2xl sm:text-3xl font-bold text-slate-900 dark:text-[#F0F3F6]">
              {openedSubject.name}
            </h1>
            <p className="text-xs sm:text-sm text-slate-600 dark:text-[#A3ADBA]">
              {openedSubject.category} · {openedSubject.level} · Progress {metrics.progressPercent}% ({metrics.masteredCount}/{openedSubject.concepts.length} mastered)
            </p>
          </div>

          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              onClick={() => onSelectSubject(openedSubject.id, 'upload')}
              className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg text-xs font-medium bg-white dark:bg-[#20262E] border border-slate-300 dark:border-[#394553] text-slate-800 dark:text-[#F0F3F6]"
            >
              <Upload className="w-3.5 h-3.5" />
              <span>Upload Material</span>
            </button>
            <button
              type="button"
              onClick={() => onSelectSubject(openedSubject.id, 'graph')}
              className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg text-xs font-medium bg-white dark:bg-[#20262E] border border-slate-300 dark:border-[#394553] text-slate-800 dark:text-[#F0F3F6]"
            >
              <GitBranch className="w-3.5 h-3.5" />
              <span>Knowledge Graph</span>
            </button>
            <button
              type="button"
              onClick={() => onSelectSubject(openedSubject.id, 'practice')}
              className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg text-xs font-medium bg-white dark:bg-[#20262E] border border-slate-300 dark:border-[#394553] text-slate-800 dark:text-[#F0F3F6]"
            >
              <ClipboardCheck className="w-3.5 h-3.5" />
              <span>Start Practice</span>
            </button>
            <button
              type="button"
              onClick={() => onSelectSubject(openedSubject.id, 'study')}
              className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg text-xs font-semibold bg-slate-900 dark:bg-[#A8B5C4] text-white dark:text-[#171B21]"
            >
              <BookOpen className="w-3.5 h-3.5" />
              <span>Start Studying</span>
            </button>
          </div>
        </div>

        {/* Progress Bar */}
        <div className="cb-steel-card rounded-2xl p-5 space-y-2">
          <div className="flex items-center justify-between text-xs font-medium text-slate-700 dark:text-[#F0F3F6]">
            <span>Subject Mastery Progress</span>
            <span className="font-mono">{metrics.progressPercent}% · {metrics.nextRecommendedActivity.label}</span>
          </div>
          <div className="h-2.5 w-full rounded-full bg-slate-200 dark:bg-[#171B21] overflow-hidden">
            <div
              className="h-full rounded-full bg-emerald-500 transition-all"
              style={{ width: `${metrics.progressPercent}%` }}
            />
          </div>
        </div>

        {/* Chapters + Uploaded Materials Grid */}
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
          <section className="lg:col-span-6 cb-steel-card rounded-2xl p-5 space-y-4">
            <div className="flex items-center gap-2">
              <Layers className="w-4 h-4 text-[#A8B5C4]" />
              <h2 className="font-display text-base font-semibold text-slate-900 dark:text-[#F0F3F6]">
                Chapters ({openedSubject.chapters.length})
              </h2>
            </div>
            {openedSubject.chapters.length === 0 ? (
              <p className="text-xs text-slate-500 dark:text-[#A3ADBA]">
                No chapters detected yet. Upload a PDF, PPTX, or image notes file to extract chapters.
              </p>
            ) : (
              <div className="space-y-2.5">
                {openedSubject.chapters.map((ch) => (
                  <div
                    key={ch.id}
                    className="p-3.5 rounded-xl bg-slate-50 dark:bg-[#20262E] border border-slate-200 dark:border-[#394553]"
                  >
                    <div className="text-sm font-semibold text-slate-900 dark:text-[#F0F3F6]">
                      {ch.order}. {ch.title}
                    </div>
                    {ch.topics.length > 0 && (
                      <div className="text-xs text-slate-600 dark:text-[#A3ADBA] mt-1">
                        {ch.topics.join(' · ')}
                      </div>
                    )}
                  </div>
                ))}
              </div>
            )}
          </section>

          <section className="lg:col-span-6 cb-steel-card rounded-2xl p-5 space-y-4">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2">
                <FileText className="w-4 h-4 text-[#A8B5C4]" />
                <h2 className="font-display text-base font-semibold text-slate-900 dark:text-[#F0F3F6]">
                  Uploaded Materials ({openedSubject.materials.length})
                </h2>
              </div>
              <button
                type="button"
                onClick={() => onSelectSubject(openedSubject.id, 'upload')}
                className="text-xs font-medium text-slate-700 dark:text-[#A8B5C4] hover:underline"
              >
                + Add File
              </button>
            </div>
            {openedSubject.materials.length === 0 ? (
              <p className="text-xs text-slate-500 dark:text-[#A3ADBA]">
                No documents uploaded to this subject yet.
              </p>
            ) : (
              <div className="space-y-2.5">
                <input
                  ref={replaceInputRef}
                  type="file"
                  accept=".pdf,.ppt,.pptx,.png,.jpg,.jpeg,.txt,.md"
                  className="hidden"
                  onChange={async (e) => {
                    const file = e.target.files?.[0];
                    const mid = replaceTargetId;
                    setReplaceTargetId(null);
                    if (!file || !mid) return;
                    setBusyMaterialId(mid);
                    setMaterialError('');
                    try {
                      await onReplaceMaterial(openedSubject.id, mid, file);
                    } catch (err) {
                      setMaterialError(
                        err instanceof Error ? err.message : 'Failed to replace material.'
                      );
                    } finally {
                      setBusyMaterialId(null);
                      if (replaceInputRef.current) replaceInputRef.current.value = '';
                    }
                  }}
                />
                {materialError && (
                  <p className="text-xs text-rose-500">{materialError}</p>
                )}
                {openedSubject.materials.map((m) => (
                  <div
                    key={m.id}
                    className="p-3.5 rounded-xl bg-slate-50 dark:bg-[#20262E] border border-slate-200 dark:border-[#394553] flex flex-wrap items-center justify-between gap-3"
                  >
                    <div className="min-w-0 flex-1">
                      <div className="text-xs font-semibold text-slate-900 dark:text-[#F0F3F6] truncate">
                        {m.fileName}
                      </div>
                      <div className="text-[11px] text-slate-500 dark:text-[#A3ADBA] mt-0.5">
                        {(m.sourceFormat || 'pdf').toUpperCase()} · {m.pageCount || 1} page/slide(s) · {m.uploadedAt.slice(0, 10)} ·{' '}
                        <span
                          className={
                            m.extractionStatus === 'failed'
                              ? 'text-rose-500 font-semibold'
                              : 'text-emerald-600 dark:text-emerald-400 font-medium'
                          }
                        >
                          {m.extractionStatus === 'failed'
                            ? 'Failed'
                            : `${m.conceptCount ?? 0} concepts`}
                        </span>
                      </div>
                    </div>
                    <div className="flex items-center gap-1 shrink-0">
                      <button
                        type="button"
                        onClick={() =>
                          setInspectMaterial({ subjectId: openedSubject.id, materialId: m.id })
                        }
                        aria-label={`View material ${m.fileName}`}
                        title="View details & extracted concepts"
                        className="p-1.5 rounded-lg text-slate-500 dark:text-[#A8B5C4] hover:text-slate-900 dark:hover:text-[#F0F3F6] hover:bg-slate-200/60 dark:hover:bg-[#313B47]"
                      >
                        <Eye className="w-3.5 h-3.5" />
                      </button>
                      {onPracticeMaterial && (
                        <button
                          type="button"
                          disabled={(m.conceptCount ?? 0) === 0 || busyMaterialId === m.id}
                          onClick={() => onPracticeMaterial(openedSubject.id, m.id)}
                          aria-label={`Practice ${m.fileName}`}
                          title="Practice from this PDF"
                          className="p-1.5 rounded-lg text-slate-500 dark:text-[#A8B5C4] hover:text-slate-900 dark:hover:text-[#F0F3F6] hover:bg-slate-200/60 dark:hover:bg-[#313B47] disabled:opacity-40"
                        >
                          <ClipboardCheck className="w-3.5 h-3.5" />
                        </button>
                      )}
                      <button
                        type="button"
                        disabled={busyMaterialId === m.id}
                        onClick={() => {
                          setReplaceTargetId(m.id);
                          replaceInputRef.current?.click();
                        }}
                        aria-label={`Replace material ${m.fileName}`}
                        title="Replace file"
                        className="p-1.5 rounded-lg text-slate-500 dark:text-[#A8B5C4] hover:text-slate-900 dark:hover:text-[#F0F3F6] hover:bg-slate-200/60 dark:hover:bg-[#313B47] disabled:opacity-40"
                      >
                        <Upload className="w-3.5 h-3.5" />
                      </button>
                      <button
                        type="button"
                        disabled={busyMaterialId === m.id}
                        onClick={async () => {
                          setBusyMaterialId(m.id);
                          setMaterialError('');
                          try {
                            await onReprocessMaterial(openedSubject.id, m.id);
                          } catch (err) {
                            setMaterialError(
                              err instanceof Error ? err.message : 'Failed to reprocess material.'
                            );
                          } finally {
                            setBusyMaterialId(null);
                          }
                        }}
                        aria-label={`Reprocess material ${m.fileName}`}
                        title="Reprocess local extraction"
                        className="p-1.5 rounded-lg text-slate-500 dark:text-[#A8B5C4] hover:text-slate-900 dark:hover:text-[#F0F3F6] hover:bg-slate-200/60 dark:hover:bg-[#313B47] disabled:opacity-40"
                      >
                        <RefreshCw
                          className={`w-3.5 h-3.5 ${busyMaterialId === m.id ? 'animate-spin' : ''}`}
                        />
                      </button>
                      <button
                        type="button"
                        disabled={busyMaterialId === m.id}
                        onClick={() =>
                          setDeleteTargetMaterial({
                            subjectId: openedSubject.id,
                            materialId: m.id,
                            fileName: m.fileName,
                          })
                        }
                        aria-label={`Delete material ${m.fileName}`}
                        title="Delete file"
                        className="p-1.5 rounded-lg text-slate-400 hover:text-rose-500 hover:bg-rose-500/10 disabled:opacity-40"
                      >
                        <Trash2 className="w-3.5 h-3.5" />
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </section>
        </div>

        {/* Concepts List */}
        <section className="cb-steel-card rounded-2xl p-5 space-y-4">
          <h2 className="font-display text-base font-semibold text-slate-900 dark:text-[#F0F3F6]">
            Concepts ({openedSubject.concepts.length})
          </h2>
          {openedSubject.concepts.length === 0 ? (
            <p className="text-xs text-slate-500 dark:text-[#A3ADBA]">
              No concepts mapped yet.
            </p>
          ) : (
            <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
              {openedSubject.concepts.map((c) => (
                <div
                  key={c.id}
                  className="p-4 rounded-xl bg-slate-50 dark:bg-[#20262E] border border-slate-200 dark:border-[#394553] flex flex-col justify-between gap-3"
                >
                  <div>
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-display text-sm font-semibold text-slate-900 dark:text-[#F0F3F6]">
                        {c.name}
                      </span>
                      <span className="text-xs font-mono text-slate-600 dark:text-[#A8B5C4]">
                        {c.mastery}%
                      </span>
                    </div>
                    <p className="text-xs text-slate-600 dark:text-[#A3ADBA] mt-1 line-clamp-2">
                      {c.summary}
                    </p>
                  </div>
                  <div className="flex items-center gap-2">
                    <button
                      type="button"
                      onClick={() => onSelectSubject(openedSubject.id, 'study', 'explain', c.id)}
                      className="px-2.5 py-1 rounded-md text-[11px] font-semibold bg-slate-900 dark:bg-[#536273] text-white"
                    >
                      Study
                    </button>
                    <button
                      type="button"
                      onClick={() => onSelectSubject(openedSubject.id, 'practice', undefined, c.id)}
                      className="px-2.5 py-1 rounded-md text-[11px] font-medium border border-slate-300 dark:border-[#394553] text-slate-700 dark:text-[#A8B5C4]"
                    >
                      Practice
                    </button>
                  </div>
                </div>
              ))}
            </div>
          )}
        </section>

        <MaterialDetailDrawer
          subjectId={inspectMaterial?.subjectId ?? ''}
          materialId={inspectMaterial?.materialId ?? null}
          onClose={() => setInspectMaterial(null)}
          onPracticeMaterial={onPracticeMaterial}
          onReplaceMaterial={onReplaceMaterial}
          onReprocessMaterial={onReprocessMaterial}
          onRequestDelete={(subjectId, materialId, fileName) =>
            setDeleteTargetMaterial({ subjectId, materialId, fileName })
          }
        />

        <ConfirmDialog
          isOpen={deleteTargetMaterial !== null}
          title="Delete uploaded material?"
          description={`Remove "${deleteTargetMaterial?.fileName}" and its extracted chunks from this subject? Concepts linked to quiz history remain safely preserved.`}
          confirmLabel="Delete Material"
          onCancel={() => setDeleteTargetMaterial(null)}
          onConfirm={() => {
            if (deleteTargetMaterial) {
              onDeleteMaterial(deleteTargetMaterial.subjectId, deleteTargetMaterial.materialId);
              setDeleteTargetMaterial(null);
            }
          }}
        />
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-end justify-between gap-4 border-b border-slate-200 dark:border-[#394553] pb-5">
        <div>
          <h1 className="font-display text-2xl sm:text-3xl font-bold text-slate-900 dark:text-[#F0F3F6] tracking-tight">
            My Subjects
          </h1>
          <p className="text-xs sm:text-sm text-slate-600 dark:text-[#A3ADBA] mt-1">
            Create, open, rename, or remove subjects, manage uploaded documents, inspect chapters &amp; concepts, or launch study and 3D graph views.
          </p>
        </div>
        <button
          type="button"
          onClick={onOpenAddSubject}
          data-testid="my-subjects-create-btn"
          className="inline-flex items-center gap-2 px-4 py-2 text-xs sm:text-sm font-semibold rounded-xl bg-slate-900 hover:bg-slate-800 dark:bg-[#536273] dark:hover:bg-[#627386] text-white shrink-0"
        >
          <Plus className="w-4 h-4" />
          <span>Create Subject</span>
        </button>
      </div>

      {/* Filter & Search Bar */}
      <div className="flex flex-col md:flex-row md:items-center justify-between gap-3">
        <div className="relative flex-1 max-w-md">
          <Search className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
          <input
            type="text"
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            placeholder="Search subjects or categories..."
            className="w-full pl-9 pr-3.5 py-2 text-sm bg-white dark:bg-[#20262E] border border-slate-300 dark:border-[#394553] text-slate-900 dark:text-[#F0F3F6] rounded-xl focus:outline-none focus:ring-2 focus:ring-slate-500"
          />
        </div>

        <select
          aria-label="Filter by category"
          value={streamFilter}
          onChange={(e) => setStreamFilter(e.target.value)}
          className="px-3 py-2 text-sm bg-white dark:bg-[#20262E] border border-slate-300 dark:border-[#394553] text-slate-900 dark:text-[#F0F3F6] rounded-xl"
        >
          <option value="All">All Categories ({subjects.length})</option>
          {allCategories.map((c) => (
            <option key={c} value={c}>
              {c}
            </option>
          ))}
        </select>
      </div>

      {/* Subject List */}
      <div className="space-y-3">
        {visibleSubjects.length === 0 ? (
          <div className="cb-steel-card rounded-2xl p-8 text-center text-sm text-slate-600 dark:text-[#A3ADBA]">
            No subjects match your search or filter. Click Create Subject to add one.
          </div>
        ) : (
          visibleSubjects.map((subject) => {
            const metrics = computeSubjectMetrics(subject);
            const isEditing = editingId === subject.id;
            const isHighlighted = selectedSubjectId === subject.id;
            return (
              <div
                key={subject.id}
                data-testid={`manage-subject-${subject.id}`}
                className={`cb-steel-card rounded-2xl p-5 flex flex-col xl:flex-row xl:items-center justify-between gap-4 ${
                  isHighlighted ? 'ring-1 ring-[#A8B5C4]' : ''
                }`}
              >
                <div className="flex-1 min-w-0 space-y-2">
                  {isEditing ? (
                    <div className="flex flex-wrap items-center gap-2">
                      <input
                        type="text"
                        value={renameValue}
                        onChange={(e) => setRenameValue(e.target.value)}
                        onKeyDown={(e) => {
                          if (e.key === 'Enter') submitRename(subject.id);
                          if (e.key === 'Escape') setEditingId(null);
                        }}
                        className="px-3 py-1.5 text-sm bg-white dark:bg-[#171B21] border border-slate-500 dark:border-[#A8B5C4] text-slate-900 dark:text-[#F0F3F6] rounded-lg min-w-[220px]"
                        autoFocus
                      />
                      <button
                        type="button"
                        onClick={() => submitRename(subject.id)}
                        className="inline-flex items-center gap-1 px-3 py-1.5 text-xs font-semibold text-white bg-slate-900 dark:bg-[#536273] rounded-lg"
                      >
                        <Check className="w-3.5 h-3.5" />
                        <span>Save</span>
                      </button>
                      <button
                        type="button"
                        onClick={() => setEditingId(null)}
                        className="inline-flex items-center gap-1 px-2.5 py-1.5 text-xs border border-slate-300 dark:border-[#394553] text-slate-600 dark:text-[#A3ADBA] rounded-lg"
                      >
                        <X className="w-3.5 h-3.5" />
                        <span>Cancel</span>
                      </button>
                    </div>
                  ) : (
                    <div className="flex flex-wrap items-center gap-2">
                      <button
                        type="button"
                        onClick={() => setOpenedSubjectId(subject.id)}
                        className="font-display text-lg font-bold text-slate-900 dark:text-[#F0F3F6] hover:underline text-left"
                      >
                        {subject.name}
                      </button>
                      <button
                        type="button"
                        onClick={() => startRename(subject)}
                        aria-label={`Rename ${subject.name}`}
                        className="p-1 text-slate-400 hover:text-slate-700 dark:hover:text-[#F0F3F6]"
                      >
                        <Edit3 className="w-3.5 h-3.5" />
                      </button>
                    </div>
                  )}

                  <div className="flex flex-wrap items-center gap-x-2.5 gap-y-1 text-xs text-slate-500 dark:text-[#A3ADBA]">
                    <select
                      aria-label={`Category for ${subject.name}`}
                      value={subject.category}
                      onChange={(e) => onChangeCategory(subject.id, e.target.value)}
                      className="text-xs bg-slate-50 dark:bg-[#171B21] border border-slate-200 dark:border-[#394553] text-slate-700 dark:text-[#F0F3F6] rounded px-2 py-0.5"
                    >
                      {Array.from(new Set([...ACADEMIC_STREAM_CATALOG.map((g) => g.category), subject.category])).map((cat) => (
                        <option key={cat} value={cat}>
                          {cat}
                        </option>
                      ))}
                    </select>
                    <span>·</span>
                    <span>{subject.materials.length} materials</span>
                    <span>·</span>
                    <span>{subject.chapters.length} chapters</span>
                    <span>·</span>
                    <span>{subject.concepts.length} concepts</span>
                    <span>·</span>
                    <span className="font-mono font-semibold text-emerald-600 dark:text-emerald-400">
                      {metrics.progressPercent}% mastery
                    </span>
                  </div>
                </div>

                <div className="flex flex-wrap items-center gap-2 shrink-0">
                  <button
                    type="button"
                    onClick={() => setOpenedSubjectId(subject.id)}
                    className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-semibold rounded-lg bg-slate-100 dark:bg-[#20262E] border border-slate-300 dark:border-[#394553] text-slate-800 dark:text-[#F0F3F6]"
                  >
                    <FolderOpen className="w-3.5 h-3.5" />
                    <span>Open Subject</span>
                  </button>
                  <button
                    type="button"
                    onClick={() => onSelectSubject(subject.id, 'upload')}
                    className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium rounded-lg bg-white dark:bg-[#171B21] border border-slate-300 dark:border-[#394553] text-slate-700 dark:text-[#A8B5C4]"
                  >
                    <Upload className="w-3.5 h-3.5" />
                    <span>Upload</span>
                  </button>
                  <button
                    type="button"
                    onClick={() => onSelectSubject(subject.id, 'practice')}
                    className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium rounded-lg bg-white dark:bg-[#171B21] border border-slate-300 dark:border-[#394553] text-slate-700 dark:text-[#A8B5C4]"
                  >
                    <ClipboardCheck className="w-3.5 h-3.5" />
                    <span>Practice</span>
                  </button>
                  <button
                    type="button"
                    onClick={() => onSelectSubject(subject.id, 'graph')}
                    className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium rounded-lg bg-white dark:bg-[#171B21] border border-slate-300 dark:border-[#394553] text-slate-700 dark:text-[#A8B5C4]"
                  >
                    <GitBranch className="w-3.5 h-3.5" />
                    <span>Graph</span>
                  </button>
                  <button
                    type="button"
                    onClick={() => onSelectSubject(subject.id, 'study')}
                    className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-semibold rounded-lg bg-slate-900 dark:bg-[#536273] text-white"
                  >
                    <BookOpen className="w-3.5 h-3.5" />
                    <span>Study</span>
                  </button>
                  <button
                    type="button"
                    onClick={() => setDeleteTargetSubject(subject)}
                    aria-label={`Delete ${subject.name}`}
                    className="p-2 rounded-lg border border-slate-200 dark:border-[#394553] text-slate-400 hover:text-rose-500 hover:border-rose-500/40"
                  >
                    <Trash2 className="w-4 h-4" />
                  </button>
                </div>
              </div>
            );
          })
        )}
      </div>

      <ConfirmDialog
        isOpen={deleteTargetSubject !== null}
        title="Delete Subject?"
        description={`Delete "${deleteTargetSubject?.name}" along with all uploaded materials, chapters, concepts, and chat history? This cannot be undone.`}
        confirmLabel="Delete Subject"
        onCancel={() => setDeleteTargetSubject(null)}
        onConfirm={() => {
          if (deleteTargetSubject) {
            onDeleteSubject(deleteTargetSubject.id);
            setDeleteTargetSubject(null);
          }
        }}
      />
    </div>
  );
}

import {
  AlertTriangle,
  CheckCircle2,
  ClipboardCheck,
  Eye,
  FileImage,
  FileSpreadsheet,
  FileText,
  Loader2,
  RefreshCw,
  Sparkles,
  Trash2,
  Upload,
} from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import { ACADEMIC_STREAM_CATALOG } from '../data/subjectCatalog';
import type {
  DetectedMaterialAnalysis,
  MaterialExtractionMeta,
  Subject,
} from '../types/learning';
import { analyzeStudyMaterial, confirmMaterialSave } from '../utils/apiClient';
import { ConfirmDialog } from './ConfirmAndToast';
import { MaterialDetailDrawer } from './MaterialDetailDrawer';

interface UploadMaterialViewProps {
  subjects: Subject[];
  defaultSubjectId?: string;
  onMaterialSaved: (
    savedSubject: Subject,
    isNewSubject: boolean,
    hasMorePending?: boolean
  ) => void;
  onDeleteMaterial: (subjectId: string, materialId: string) => void;
  onReplaceMaterial: (subjectId: string, materialId: string, file: File) => Promise<void>;
  onReprocessMaterial: (subjectId: string, materialId: string) => Promise<void>;
  onPracticeMaterial?: (subjectId: string, materialId: string) => void;
}

interface QueuedFileItem {
  id: string;
  file: File;
  progress: number;
  status: 'queued' | 'extracting' | 'analyzed' | 'saved' | 'error';
  error?: string;
  base64Data?: string;
  analysis?: DetectedMaterialAnalysis;
  extractionMeta?: MaterialExtractionMeta;
}

const MAX_CLIENT_BYTES = 20 * 1024 * 1024;
const ALLOWED_EXTENSIONS = ['.pdf', '.ppt', '.pptx', '.png', '.jpg', '.jpeg', '.txt', '.md'];

function readFileAsBase64(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => {
      const result = String(reader.result ?? '');
      const commaIdx = result.indexOf(',');
      resolve(commaIdx >= 0 ? result.slice(commaIdx + 1) : result);
    };
    reader.onerror = () => reject(new Error('Failed to read selected file.'));
    reader.readAsDataURL(file);
  });
}

function getFileExtension(name: string): string {
  const dot = name.lastIndexOf('.');
  return dot >= 0 ? name.slice(dot).toLowerCase() : '';
}

function inferMimeType(file: File): string {
  if (file.type) return file.type;
  const ext = getFileExtension(file.name);
  if (ext === '.pdf') return 'application/pdf';
  if (ext === '.pptx') return 'application/vnd.openxmlformats-officedocument.presentationml.presentation';
  if (ext === '.ppt') return 'application/vnd.ms-powerpoint';
  if (ext === '.png') return 'image/png';
  if (ext === '.jpg' || ext === '.jpeg') return 'image/jpeg';
  return 'text/plain';
}

export function UploadMaterialView({
  subjects,
  defaultSubjectId,
  onMaterialSaved,
  onDeleteMaterial,
  onReplaceMaterial,
  onReprocessMaterial,
  onPracticeMaterial,
}: UploadMaterialViewProps) {
  const fileInputRef = useRef<HTMLInputElement>(null);
  const [isDragging, setIsDragging] = useState(false);
  const [queue, setQueue] = useState<QueuedFileItem[]>([]);
  const [pastedNotes, setPastedNotes] = useState('');
  const [noteTitle, setNoteTitle] = useState('');
  const [isAnalyzing, setIsAnalyzing] = useState(false);
  const [isSaving, setIsSaving] = useState(false);
  const [error, setError] = useState('');

  // Active review state (for pasted notes OR selected queue item)
  const [activeQueueId, setActiveQueueId] = useState<string | null>(null);
  const [analysis, setAnalysis] = useState<DetectedMaterialAnalysis | null>(null);
  const [extractionMeta, setExtractionMeta] = useState<MaterialExtractionMeta | null>(null);
  const [targetMode, setTargetMode] = useState<'new' | 'existing'>(
    defaultSubjectId ? 'existing' : 'new'
  );
  const [existingSubjectId, setExistingSubjectId] = useState<string>(
    defaultSubjectId || subjects[0]?.id || ''
  );
  const [confirmSubjectName, setConfirmSubjectName] = useState('');
  const [confirmCategory, setConfirmCategory] = useState('Independent Learning');
  const [confirmLevel, setConfirmLevel] = useState('Undergraduate');
  const [deleteTarget, setDeleteTarget] = useState<{
    subjectId: string;
    materialId: string;
    fileName: string;
  } | null>(null);
  const [inspectTarget, setInspectTarget] = useState<{
    subjectId: string;
    materialId: string;
  } | null>(null);
  const [busyMaterialKey, setBusyMaterialKey] = useState<string | null>(null);
  const replaceDocInputRef = useRef<HTMLInputElement>(null);
  const [replacePendingTarget, setReplacePendingTarget] = useState<{
    subjectId: string;
    materialId: string;
  } | null>(null);

  useEffect(() => {
    if (!analysis && defaultSubjectId && subjects.some((s) => s.id === defaultSubjectId)) {
      setTargetMode('existing');
      setExistingSubjectId(defaultSubjectId);
    }
  }, [defaultSubjectId, subjects, analysis]);

  function addFilesToQueue(fileList: FileList | File[]) {
    setError('');
    const incoming = Array.from(fileList);
    const nextItems: QueuedFileItem[] = [];
    for (const file of incoming) {
      const ext = getFileExtension(file.name);
      if (!ALLOWED_EXTENSIONS.includes(ext)) {
        nextItems.push({
          id: `${file.name}-${Date.now()}-${Math.random()}`,
          file,
          progress: 0,
          status: 'error',
          error: `Unsupported extension "${ext}". Supported: .pdf, .pptx, .ppt, .png, .jpg, .jpeg, .txt, .md`,
        });
        continue;
      }
      if (file.size === 0) {
        nextItems.push({
          id: `${file.name}-${Date.now()}-${Math.random()}`,
          file,
          progress: 0,
          status: 'error',
          error: 'Selected file is empty (0 bytes).',
        });
        continue;
      }
      if (file.size > MAX_CLIENT_BYTES) {
        nextItems.push({
          id: `${file.name}-${Date.now()}-${Math.random()}`,
          file,
          progress: 0,
          status: 'error',
          error: 'File exceeds 20 MB limit.',
        });
        continue;
      }
      nextItems.push({
        id: `${file.name}-${Date.now()}-${Math.random()}`,
        file,
        progress: 10,
        status: 'queued',
      });
    }
    setQueue((prev) => [...prev, ...nextItems]);
  }

  function applyResultToPreview(
    result: DetectedMaterialAnalysis,
    meta: MaterialExtractionMeta,
    qId: string | null
  ) {
    setActiveQueueId(qId);
    setAnalysis(result);
    setExtractionMeta(meta);
    const matchedExisting = result.detectedSubject
      ? subjects.find(
          (s) => s.name.trim().toLowerCase() === result.detectedSubject.trim().toLowerCase()
        )
      : undefined;
    const hasValidDefault = Boolean(
      defaultSubjectId && subjects.some((s) => s.id === defaultSubjectId)
    );
    if (matchedExisting) {
      setTargetMode('existing');
      setExistingSubjectId(matchedExisting.id);
    } else if (hasValidDefault && defaultSubjectId) {
      setTargetMode('existing');
      setExistingSubjectId(defaultSubjectId);
    } else {
      setTargetMode('new');
    }
    setConfirmSubjectName(result.detectedSubject || '');
    setConfirmCategory(result.suggestedCategory || 'Independent Learning');
    setConfirmLevel(result.suggestedLevel || 'Undergraduate');
  }

  async function processSingleQueuedFile(item: QueuedFileItem) {
    setQueue((prev) =>
      prev.map((q) => (q.id === item.id ? { ...q, status: 'extracting', progress: 45, error: undefined } : q))
    );
    try {
      const ext = getFileExtension(item.file.name);
      const mimeType = inferMimeType(item.file);
      let base64Data: string | undefined;
      let textContent: string | undefined;

      if (ext === '.txt' || ext === '.md') {
        textContent = await item.file.text();
      } else {
        base64Data = await readFileAsBase64(item.file);
      }

      const { analysis: resAnalysis, extractionMeta: resMeta } = await analyzeStudyMaterial({
        fileName: item.file.name,
        mimeType,
        base64Data,
        textContent,
        existingSubjectNames: subjects.map((s) => s.name),
      });

      setQueue((prev) =>
        prev.map((q) =>
          q.id === item.id
            ? {
                ...q,
                status: 'analyzed',
                progress: 100,
                base64Data,
                analysis: resAnalysis,
                extractionMeta: resMeta,
              }
            : q
        )
      );
      applyResultToPreview(resAnalysis, resMeta, item.id);
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Local extraction failed.';
      setQueue((prev) =>
        prev.map((q) => (q.id === item.id ? { ...q, status: 'error', progress: 0, error: msg } : q))
      );
      setError(msg);
    }
  }

  async function handleProcessAllQueued() {
    setError('');
    setIsAnalyzing(true);
    try {
      const pending = queue.filter((q) => q.status === 'queued');
      for (const item of pending) {
        await processSingleQueuedFile(item);
      }
    } finally {
      setIsAnalyzing(false);
    }
  }

  async function handleAnalyzeNotes(e: React.FormEvent) {
    e.preventDefault();
    if (!pastedNotes.trim()) {
      setError('Select files above or paste at least 20 characters of study notes.');
      return;
    }
    setError('');
    setIsAnalyzing(true);
    try {
      const { analysis: resAnalysis, extractionMeta: resMeta } = await analyzeStudyMaterial({
        fileName: noteTitle.trim() ? `${noteTitle.trim()}.txt` : 'study_notes.txt',
        mimeType: 'text/plain',
        textContent: pastedNotes.trim(),
        existingSubjectNames: subjects.map((s) => s.name),
      });
      applyResultToPreview(resAnalysis, resMeta, null);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to analyze study notes.');
    } finally {
      setIsAnalyzing(false);
    }
  }

  async function handleConfirmSave() {
    if (!analysis || !extractionMeta || isSaving) return;
    setError('');
    if (targetMode === 'new' && !confirmSubjectName.trim()) {
      setError('Please enter a subject name before saving.');
      return;
    }
    if (targetMode === 'existing' && !existingSubjectId) {
      setError('Please select an existing subject.');
      return;
    }

    const wasNewSubject =
      targetMode === 'new' &&
      !subjects.some((s) => s.name.trim().toLowerCase() === confirmSubjectName.trim().toLowerCase());

    const activeQueueItem = activeQueueId
      ? queue.find((q) => q.id === activeQueueId)
      : undefined;

    setIsSaving(true);
    try {
      const savedSubject = await confirmMaterialSave({
        targetMode,
        existingSubjectId: targetMode === 'existing' ? existingSubjectId : undefined,
        customSubjectName: confirmSubjectName.trim(),
        customCategory: confirmCategory.trim() || 'Independent Learning',
        customLevel: confirmLevel.trim() || 'Undergraduate',
        fileName: extractionMeta.fileName,
        fileHash: extractionMeta.fileHash,
        mimeType: extractionMeta.mimeType,
        extractedText: extractionMeta.extractedText,
        rawExcerpt: extractionMeta.excerpt,
        pageCount: extractionMeta.pageCount,
        totalChars: extractionMeta.totalChars,
        isScanned: extractionMeta.isScanned,
        base64Data: activeQueueItem?.base64Data,
        analysis,
      });

      const nextQueue = activeQueueId
        ? queue.map((q) =>
            q.id === activeQueueId ? { ...q, status: 'saved' as const, progress: 100 } : q
          )
        : queue;
      if (activeQueueId) {
        setQueue(nextQueue);
      }

      const nextAnalyzed = nextQueue.find(
        (q) => q.id !== activeQueueId && q.status === 'analyzed' && q.analysis && q.extractionMeta
      );
      const hasMorePending = nextQueue.some(
        (q) => q.id !== activeQueueId && (q.status === 'analyzed' || q.status === 'queued')
      );

      onMaterialSaved(savedSubject, wasNewSubject, hasMorePending);

      if (nextAnalyzed && nextAnalyzed.analysis && nextAnalyzed.extractionMeta) {
        applyResultToPreview(nextAnalyzed.analysis, nextAnalyzed.extractionMeta, nextAnalyzed.id);
      } else {
        setActiveQueueId(null);
        setAnalysis(null);
        setExtractionMeta(null);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to save material.');
    } finally {
      setIsSaving(false);
    }
  }

  const allUploadedMaterials = subjects.flatMap((subj) =>
    subj.materials.map((m) => ({ ...m, subjectId: subj.id, subjectName: subj.name }))
  );

  return (
    <div className="space-y-6 max-w-5xl mx-auto">
      <div className="border-b border-slate-200 dark:border-[#394553] pb-5">
        <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-500 dark:text-[#A8B5C4]">
          100% Local Extraction Engine — Zero Gemini/LLM Document Processing
        </div>
        <h1 className="font-display text-2xl sm:text-3xl font-bold text-slate-900 dark:text-[#F0F3F6] mt-1">
          Upload Study Materials
        </h1>
        <p className="text-xs sm:text-sm text-slate-600 dark:text-[#A3ADBA] mt-1">
          Supports <strong>.pdf</strong> (PyMuPDF + Tesseract OCR), <strong>.pptx / .ppt</strong> (slide &amp; speaker notes), and <strong>.png / .jpg / .jpeg</strong> (local Tesseract OCR), plus plain study notes.
        </p>
      </div>

      {!analysis ? (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
          {/* Multi-file Drop Zone + Queue */}
          <section className="lg:col-span-7 cb-steel-card rounded-2xl p-6 space-y-5">
            <div
              onDragOver={(e) => {
                e.preventDefault();
                setIsDragging(true);
              }}
              onDragLeave={() => setIsDragging(false)}
              onDrop={(e) => {
                e.preventDefault();
                setIsDragging(false);
                if (e.dataTransfer.files?.length) addFilesToQueue(e.dataTransfer.files);
              }}
              onClick={() => fileInputRef.current?.click()}
              data-testid="upload-dropzone"
              className={`cursor-pointer rounded-2xl border-2 border-dashed p-8 text-center transition-colors ${
                isDragging
                  ? 'border-[#A8B5C4] bg-slate-100 dark:bg-[#2C3540]/60'
                  : 'border-slate-300 dark:border-[#394553] bg-slate-50 dark:bg-[#20262E] hover:border-slate-400 dark:hover:border-[#536273]'
              }`}
            >
              <Upload className="w-8 h-8 mx-auto text-slate-500 dark:text-[#A8B5C4] mb-3" />
              <div className="text-sm font-semibold text-slate-900 dark:text-[#F0F3F6]">
                Drag &amp; drop files here, or click to browse multiple files
              </div>
              <p className="text-xs text-slate-500 dark:text-[#A3ADBA] mt-1">
                PDF (.pdf) · PowerPoint (.pptx, .ppt) · Images (.png, .jpg, .jpeg) · Notes (.txt, .md)
              </p>
              <input
                ref={fileInputRef}
                type="file"
                multiple
                accept=".pdf,.ppt,.pptx,.png,.jpg,.jpeg,.txt,.md"
                className="sr-only"
                onChange={(e) => {
                  if (e.target.files?.length) addFilesToQueue(e.target.files);
                  e.target.value = '';
                }}
              />
            </div>

            {queue.length > 0 && (
              <div className="space-y-3">
                <div className="flex items-center justify-between">
                  <span className="text-xs font-semibold text-slate-800 dark:text-[#F0F3F6]">
                    Upload Queue ({queue.length})
                  </span>
                  <button
                    type="button"
                    disabled={isAnalyzing || !queue.some((q) => q.status === 'queued')}
                    onClick={handleProcessAllQueued}
                    data-testid="process-queue-btn"
                    className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg text-xs font-semibold bg-slate-900 dark:bg-[#A8B5C4] text-white dark:text-[#171B21] disabled:opacity-45"
                  >
                    {isAnalyzing ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Sparkles className="w-3.5 h-3.5" />}
                    <span>Extract All Locally</span>
                  </button>
                </div>

                <ul className="space-y-2">
                  {queue.map((item) => {
                    const ext = getFileExtension(item.file.name);
                    const Icon =
                      ext === '.pptx' || ext === '.ppt'
                        ? FileSpreadsheet
                        : ext === '.png' || ext === '.jpg' || ext === '.jpeg'
                          ? FileImage
                          : FileText;
                    return (
                      <li
                        key={item.id}
                        className="p-3 rounded-xl bg-slate-50 dark:bg-[#20262E] border border-slate-200 dark:border-[#394553] space-y-2"
                      >
                        <div className="flex items-center justify-between gap-2 text-xs">
                          <div className="flex items-center gap-2 min-w-0">
                            <Icon className="w-4 h-4 text-[#A8B5C4] shrink-0" />
                            <span className="font-medium text-slate-900 dark:text-[#F0F3F6] truncate">
                              {item.file.name}
                            </span>
                            <span className="text-[11px] text-slate-500 dark:text-[#A3ADBA] shrink-0">
                              ({Math.round(item.file.size / 1024)} KB)
                            </span>
                          </div>
                          <div className="flex items-center gap-2 shrink-0">
                            <span
                              className={`text-[11px] font-semibold capitalize ${
                                item.status === 'error'
                                  ? 'text-rose-500'
                                  : item.status === 'analyzed' || item.status === 'saved'
                                    ? 'text-emerald-500'
                                    : 'text-slate-500 dark:text-[#A8B5C4]'
                              }`}
                            >
                              {item.status}
                            </span>
                            {item.status === 'analyzed' && item.analysis && item.extractionMeta && (
                              <button
                                type="button"
                                onClick={() =>
                                  applyResultToPreview(item.analysis!, item.extractionMeta!, item.id)
                                }
                                className="px-2 py-1 rounded text-[11px] font-semibold bg-slate-900 dark:bg-[#536273] text-white"
                              >
                                Review
                              </button>
                            )}
                          </div>
                        </div>

                        <div className="h-1.5 w-full rounded-full bg-slate-200 dark:bg-[#171B21] overflow-hidden">
                          <div
                            className={`h-full rounded-full transition-all ${
                              item.status === 'error' ? 'bg-rose-500' : 'bg-emerald-500'
                            }`}
                            style={{ width: `${item.progress}%` }}
                          />
                        </div>

                        {item.error && (
                          <p className="text-[11px] text-rose-600 dark:text-rose-300">{item.error}</p>
                        )}
                      </li>
                    );
                  })}
                </ul>
              </div>
            )}
          </section>

          {/* Direct Paste Notes Fallback */}
          <form onSubmit={handleAnalyzeNotes} className="lg:col-span-5 cb-steel-card rounded-2xl p-6 space-y-4">
            <h2 className="font-display text-base font-semibold text-slate-900 dark:text-[#F0F3F6]">
              Or Paste Study Notes
            </h2>
            <input
              type="text"
              value={noteTitle}
              onChange={(e) => setNoteTitle(e.target.value)}
              placeholder="Optional note title (e.g. Thermodynamics Ch 3)"
              className="w-full px-3 py-2 text-xs rounded-lg bg-slate-50 dark:bg-[#171B21] border border-slate-300 dark:border-[#394553] text-slate-900 dark:text-[#F0F3F6]"
            />
            <textarea
              rows={7}
              value={pastedNotes}
              onChange={(e) => setPastedNotes(e.target.value)}
              placeholder="Paste syllabus notes, definitions, or bullet points..."
              className="w-full px-3 py-2 text-xs rounded-lg bg-slate-50 dark:bg-[#171B21] border border-slate-300 dark:border-[#394553] text-slate-900 dark:text-[#F0F3F6]"
            />
            <button
              type="submit"
              disabled={isAnalyzing}
              className="w-full py-2.5 rounded-xl text-xs font-semibold bg-slate-900 dark:bg-[#536273] text-white disabled:opacity-50"
            >
              {isAnalyzing ? 'Extracting...' : 'Extract & Analyze Notes'}
            </button>
          </form>
        </div>
      ) : (
        /* Review & Confirm Extracted Material */
        <section className="cb-steel-card rounded-2xl p-6 space-y-6">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 border-b border-slate-200 dark:border-[#394553] pb-4">
            <div className="flex items-start gap-3">
              <CheckCircle2 className="w-5 h-5 text-emerald-500 mt-0.5 shrink-0" />
              <div>
                <h2 className="font-display text-lg font-bold text-slate-900 dark:text-[#F0F3F6]">
                  Local Extraction Preview: {extractionMeta?.fileName}
                </h2>
                <p className="text-xs text-slate-600 dark:text-[#A3ADBA] mt-0.5">
                  <strong className="text-emerald-600 dark:text-emerald-400">
                    {extractionMeta?.extractionEngineStatus || 'Local PDF Extraction Active'}
                  </strong>{' '}
                  · {extractionMeta?.pageCount} {extractionMeta?.unitLabel === 'slide' ? 'slide(s)' : 'page(s)'} ·{' '}
                  {extractionMeta?.totalChars.toLocaleString()} chars · {analysis.concepts.length} concept(s)
                </p>
              </div>
            </div>
            <button
              type="button"
              onClick={() => {
                setAnalysis(null);
                setExtractionMeta(null);
                setError('');
              }}
              className="text-xs font-medium text-slate-600 dark:text-[#A8B5C4] hover:underline"
            >
              Upload Another File
            </button>
          </div>

          {/* Target Subject Selection */}
          <div className="grid grid-cols-1 md:grid-cols-3 gap-3 bg-slate-50 dark:bg-[#20262E] p-4 rounded-xl border border-slate-200 dark:border-[#394553]">
            <div>
              <label className="block text-[11px] font-medium text-slate-600 dark:text-[#A3ADBA] mb-1">
                Destination
              </label>
              <select
                value={targetMode}
                onChange={(e) => setTargetMode(e.target.value as 'new' | 'existing')}
                className="w-full px-3 py-2 text-xs rounded-lg bg-white dark:bg-[#171B21] border border-slate-300 dark:border-[#394553] text-slate-900 dark:text-[#F0F3F6]"
              >
                <option value="new">Create New Subject</option>
                {subjects.length > 0 && <option value="existing">Add to Existing Subject</option>}
              </select>
            </div>

            {targetMode === 'existing' ? (
              <div className="md:col-span-2">
                <label className="block text-[11px] font-medium text-slate-600 dark:text-[#A3ADBA] mb-1">
                  Existing Subject
                </label>
                <select
                  value={existingSubjectId}
                  onChange={(e) => setExistingSubjectId(e.target.value)}
                  className="w-full px-3 py-2 text-xs rounded-lg bg-white dark:bg-[#171B21] border border-slate-300 dark:border-[#394553] text-slate-900 dark:text-[#F0F3F6]"
                >
                  {subjects.map((s) => (
                    <option key={s.id} value={s.id}>
                      {s.name} ({s.category})
                    </option>
                  ))}
                </select>
              </div>
            ) : (
              <>
                <div>
                  <label className="block text-[11px] font-medium text-slate-600 dark:text-[#A3ADBA] mb-1">
                    Subject Name
                  </label>
                  <input
                    type="text"
                    value={confirmSubjectName}
                    onChange={(e) => setConfirmSubjectName(e.target.value)}
                    placeholder="Enter subject name..."
                    className="w-full px-3 py-2 text-xs rounded-lg bg-white dark:bg-[#171B21] border border-slate-300 dark:border-[#394553] text-slate-900 dark:text-[#F0F3F6]"
                  />
                </div>
                <div>
                  <label className="block text-[11px] font-medium text-slate-600 dark:text-[#A3ADBA] mb-1">
                    Category
                  </label>
                  <select
                    value={confirmCategory}
                    onChange={(e) => setConfirmCategory(e.target.value)}
                    className="w-full px-3 py-2 text-xs rounded-lg bg-white dark:bg-[#171B21] border border-slate-300 dark:border-[#394553] text-slate-900 dark:text-[#F0F3F6]"
                  >
                    {ACADEMIC_STREAM_CATALOG.map((g) => (
                      <option key={g.category} value={g.category}>
                        {g.category}
                      </option>
                    ))}
                  </select>
                </div>
              </>
            )}
          </div>

          {/* Extracted Concepts List */}
          <div className="space-y-2.5 max-h-72 overflow-y-auto pr-1">
            {analysis.concepts.map((c) => (
              <div
                key={c.tempId}
                className="p-3.5 rounded-xl bg-slate-50 dark:bg-[#20262E] border border-slate-200 dark:border-[#394553] space-y-1 text-xs"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="font-semibold text-slate-900 dark:text-[#F0F3F6]">
                    {c.name}{' '}
                    <span className="font-normal text-slate-500 dark:text-[#A3ADBA] capitalize">
                      ({c.difficulty})
                    </span>
                  </span>
                  <span className="font-mono text-[11px] text-slate-500 dark:text-[#A8B5C4]">
                    {extractionMeta?.unitLabel === 'slide' ? 'Slide' : 'Page'}{' '}
                    {(c.sourcePages || [1]).join(', ')}
                    {typeof c.importanceScore === 'number' &&
                      ` · Importance ${Math.round(c.importanceScore * 100)}%`}
                  </span>
                </div>
                <p className="text-slate-600 dark:text-[#A3ADBA]">{c.summary}</p>
                {c.keywords && c.keywords.length > 0 && (
                  <div className="text-[11px] text-slate-500 dark:text-[#8E9BAA]">
                    Keywords: {c.keywords.slice(0, 5).join(', ')}
                  </div>
                )}
              </div>
            ))}
          </div>

          <div className="flex justify-end gap-3 pt-2 border-t border-slate-200 dark:border-[#394553]">
            <button
              type="button"
              disabled={isSaving}
              onClick={handleConfirmSave}
              data-testid="confirm-save-material-btn"
              className="inline-flex items-center gap-2 px-5 py-2.5 rounded-xl text-xs font-semibold bg-slate-900 dark:bg-[#A8B5C4] text-white dark:text-[#171B21] disabled:opacity-50"
            >
              {isSaving ? <Loader2 className="w-4 h-4 animate-spin" /> : <CheckCircle2 className="w-4 h-4" />}
              <span>Save Extracted Material &amp; Concepts</span>
            </button>
          </div>
        </section>
      )}

      {error && (
        <div role="alert" className="p-3.5 rounded-xl bg-rose-500/10 border border-rose-500/30 text-xs text-rose-700 dark:text-rose-200 flex items-center gap-2">
          <AlertTriangle className="w-4 h-4 shrink-0" />
          <span>{error}</span>
        </div>
      )}

      {/* Document History & Uploaded Material Actions */}
      <section className="cb-steel-card rounded-2xl p-6 space-y-4">
        <div className="flex items-center justify-between gap-3">
          <h2 className="font-display text-base font-semibold text-slate-900 dark:text-[#F0F3F6]">
            Document History ({allUploadedMaterials.length})
          </h2>
          <input
            ref={replaceDocInputRef}
            type="file"
            accept=".pdf,.ppt,.pptx,.png,.jpg,.jpeg,.txt,.md"
            className="hidden"
            onChange={async (e) => {
              const file = e.target.files?.[0];
              const target = replacePendingTarget;
              setReplacePendingTarget(null);
              if (!file || !target) return;
              const key = `${target.subjectId}-${target.materialId}`;
              setBusyMaterialKey(key);
              setError('');
              try {
                await onReplaceMaterial(target.subjectId, target.materialId, file);
              } catch (err) {
                setError(err instanceof Error ? err.message : 'Failed to replace material.');
              } finally {
                setBusyMaterialKey(null);
                if (replaceDocInputRef.current) replaceDocInputRef.current.value = '';
              }
            }}
          />
        </div>
        {allUploadedMaterials.length === 0 ? (
          <p className="text-xs text-slate-500 dark:text-[#A3ADBA]">
            No documents uploaded yet. Upload a PDF, PowerPoint deck, or study image above.
          </p>
        ) : (
          <div className="space-y-2.5">
            {allUploadedMaterials.map((mat) => {
              const rowKey = `${mat.subjectId}-${mat.id}`;
              const isRowBusy = busyMaterialKey === rowKey;
              return (
                <div
                  key={rowKey}
                  className="p-3.5 rounded-xl bg-slate-50 dark:bg-[#20262E] border border-slate-200 dark:border-[#394553] flex flex-wrap items-center justify-between gap-3 text-xs"
                >
                  <div className="min-w-0 flex-1">
                    <div className="font-semibold text-slate-900 dark:text-[#F0F3F6] truncate">
                      {mat.fileName}
                    </div>
                    <div className="text-[11px] text-slate-500 dark:text-[#A3ADBA]">
                      {mat.subjectName} · {(mat.sourceFormat || 'pdf').toUpperCase()} · {mat.pageCount || 1}{' '}
                      {mat.sourceFormat === 'pptx' || mat.sourceFormat === 'ppt' ? 'slide(s)' : 'page(s)'} ·{' '}
                      {mat.uploadedAt.slice(0, 10)} ·{' '}
                      <span
                        className={
                          mat.extractionStatus === 'failed'
                            ? 'text-rose-500 font-semibold'
                            : 'text-emerald-600 dark:text-emerald-400 font-medium'
                        }
                      >
                        {mat.extractionStatus === 'failed'
                          ? 'Failed'
                          : `${mat.conceptCount ?? 0} concepts`}
                      </span>
                    </div>
                  </div>
                  <div className="flex items-center gap-1.5 shrink-0">
                    <button
                      type="button"
                      onClick={() =>
                        setInspectTarget({ subjectId: mat.subjectId, materialId: mat.id })
                      }
                      aria-label={`View details for ${mat.fileName}`}
                      title="Inspect text & extracted concepts"
                      className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg border border-slate-200 dark:border-[#394553] text-slate-600 dark:text-[#A8B5C4] hover:text-slate-900 dark:hover:text-[#F0F3F6]"
                    >
                      <Eye className="w-3.5 h-3.5" />
                      <span>View</span>
                    </button>
                    {onPracticeMaterial && (
                      <button
                        type="button"
                        disabled={(mat.conceptCount ?? 0) === 0 || isRowBusy}
                        onClick={() => onPracticeMaterial(mat.subjectId, mat.id)}
                        aria-label={`Practice ${mat.fileName}`}
                        title="Launch Practice Zone using this document"
                        className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg border border-slate-200 dark:border-[#394553] text-slate-600 dark:text-[#A8B5C4] hover:text-slate-900 dark:hover:text-[#F0F3F6] disabled:opacity-40"
                      >
                        <ClipboardCheck className="w-3.5 h-3.5" />
                        <span>Practice</span>
                      </button>
                    )}
                    <button
                      type="button"
                      disabled={isRowBusy}
                      onClick={() => {
                        setReplacePendingTarget({ subjectId: mat.subjectId, materialId: mat.id });
                        replaceDocInputRef.current?.click();
                      }}
                      aria-label={`Replace ${mat.fileName}`}
                      title="Replace document file"
                      className="p-2 rounded-lg border border-slate-200 dark:border-[#394553] text-slate-500 dark:text-[#A8B5C4] hover:text-slate-900 dark:hover:text-[#F0F3F6] disabled:opacity-40"
                    >
                      <Upload className="w-3.5 h-3.5" />
                    </button>
                    <button
                      type="button"
                      disabled={isRowBusy}
                      onClick={async () => {
                        setBusyMaterialKey(rowKey);
                        setError('');
                        try {
                          await onReprocessMaterial(mat.subjectId, mat.id);
                        } catch (err) {
                          setError(
                            err instanceof Error ? err.message : 'Failed to reprocess material.'
                          );
                        } finally {
                          setBusyMaterialKey(null);
                        }
                      }}
                      aria-label={`Reprocess ${mat.fileName}`}
                      title="Reprocess local extraction & concepts"
                      className="p-2 rounded-lg border border-slate-200 dark:border-[#394553] text-slate-500 dark:text-[#A8B5C4] hover:text-slate-900 dark:hover:text-[#F0F3F6] disabled:opacity-40"
                    >
                      {isRowBusy ? (
                        <Loader2 className="w-3.5 h-3.5 animate-spin" />
                      ) : (
                        <RefreshCw className="w-3.5 h-3.5" />
                      )}
                    </button>
                    <button
                      type="button"
                      disabled={isRowBusy}
                      onClick={() =>
                        setDeleteTarget({
                          subjectId: mat.subjectId,
                          materialId: mat.id,
                          fileName: mat.fileName,
                        })
                      }
                      aria-label={`Delete ${mat.fileName}`}
                      title="Delete file"
                      className="p-2 rounded-lg border border-slate-200 dark:border-[#394553] text-slate-400 hover:text-rose-500 hover:border-rose-500/40 disabled:opacity-40"
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                    </button>
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </section>

      <MaterialDetailDrawer
        subjectId={inspectTarget?.subjectId ?? ''}
        materialId={inspectTarget?.materialId ?? null}
        onClose={() => setInspectTarget(null)}
        onPracticeMaterial={onPracticeMaterial}
        onReplaceMaterial={onReplaceMaterial}
        onReprocessMaterial={onReprocessMaterial}
        onRequestDelete={(subjectId, materialId, fileName) =>
          setDeleteTarget({ subjectId, materialId, fileName })
        }
      />

      <ConfirmDialog
        isOpen={deleteTarget !== null}
        title="Delete Uploaded Material?"
        description={`Remove "${deleteTarget?.fileName}" from storage? Concepts linked to quiz history will remain intact.`}
        confirmLabel="Delete File"
        onCancel={() => setDeleteTarget(null)}
        onConfirm={() => {
          if (deleteTarget) {
            onDeleteMaterial(deleteTarget.subjectId, deleteTarget.materialId);
            setDeleteTarget(null);
          }
        }}
      />
    </div>
  );
}

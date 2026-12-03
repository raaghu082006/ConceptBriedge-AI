import {
  AlertTriangle,
  CheckCircle2,
  ClipboardCheck,
  FileText,
  Loader2,
  RefreshCw,
  Trash2,
  Upload,
  X,
} from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import type { MaterialDetail } from '../types/learning';
import { fetchMaterialDetailApi } from '../utils/apiClient';

interface MaterialDetailDrawerProps {
  subjectId: string;
  materialId: string | null;
  onClose: () => void;
  onPracticeMaterial?: (subjectId: string, materialId: string) => void;
  onReplaceMaterial: (subjectId: string, materialId: string, file: File) => Promise<void>;
  onReprocessMaterial: (subjectId: string, materialId: string) => Promise<void>;
  onRequestDelete: (subjectId: string, materialId: string, fileName: string) => void;
}

export function MaterialDetailDrawer({
  subjectId,
  materialId,
  onClose,
  onPracticeMaterial,
  onReplaceMaterial,
  onReprocessMaterial,
  onRequestDelete,
}: MaterialDetailDrawerProps) {
  const replaceInputRef = useRef<HTMLInputElement>(null);
  const [detail, setDetail] = useState<MaterialDetail | null>(null);
  const [isLoading, setIsLoading] = useState(false);
  const [isBusy, setIsBusy] = useState<'replace' | 'reprocess' | null>(null);
  const [error, setError] = useState('');

  async function loadDetail(sid: string, mid: string) {
    setIsLoading(true);
    setError('');
    try {
      const d = await fetchMaterialDetailApi(sid, mid);
      setDetail(d);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load material details.');
    } finally {
      setIsLoading(false);
    }
  }

  useEffect(() => {
    if (!materialId || !subjectId) {
      setDetail(null);
      setError('');
      return;
    }
    void loadDetail(subjectId, materialId);
  }, [subjectId, materialId]);

  if (!materialId) return null;

  async function handleFileSelected(file: File | undefined) {
    if (!file || !materialId) return;
    setError('');
    setIsBusy('replace');
    try {
      await onReplaceMaterial(subjectId, materialId, file);
      await loadDetail(subjectId, materialId);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to replace material.');
    } finally {
      setIsBusy(null);
      if (replaceInputRef.current) replaceInputRef.current.value = '';
    }
  }

  async function handleReprocess() {
    if (!materialId) return;
    setError('');
    setIsBusy('reprocess');
    try {
      await onReprocessMaterial(subjectId, materialId);
      await loadDetail(subjectId, materialId);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to reprocess material.');
    } finally {
      setIsBusy(null);
    }
  }

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-slate-950/60 backdrop-blur-sm"
      role="dialog"
      aria-modal="true"
      aria-label="Inspect Uploaded Material"
    >
      <div className="cb-steel-card w-full max-w-3xl max-h-[88vh] rounded-2xl p-6 flex flex-col gap-4 overflow-hidden">
        <div className="flex items-start justify-between gap-3 border-b border-slate-200 dark:border-[#394553] pb-4">
          <div className="min-w-0">
            <div className="flex items-center gap-2 text-[11px] font-semibold uppercase tracking-wider text-slate-500 dark:text-[#A8B5C4]">
              <FileText className="w-3.5 h-3.5" />
              <span>Document Inspector</span>
            </div>
            <h2 className="font-display text-lg font-bold text-slate-900 dark:text-[#F0F3F6] mt-1 truncate">
              {detail?.fileName ?? 'Loading document...'}
            </h2>
            {detail && (
              <div className="flex flex-wrap items-center gap-2 mt-1 text-xs text-slate-500 dark:text-[#A3ADBA]">
                <span>Subject: {detail.subjectName}</span>
                <span>·</span>
                <span>{(detail.sourceFormat || 'pdf').toUpperCase()}</span>
                <span>·</span>
                <span>{detail.pageCount || 1} page/slide(s)</span>
                <span>·</span>
                <span>Uploaded {detail.uploadedAt.slice(0, 10)}</span>
                <span>·</span>
                <span
                  className={`inline-flex items-center gap-1 px-2 py-0.5 rounded text-[11px] font-semibold ${
                    detail.extractionStatus === 'failed'
                      ? 'bg-rose-500/15 text-rose-600 dark:text-rose-300'
                      : 'bg-emerald-500/15 text-emerald-700 dark:text-emerald-300'
                  }`}
                >
                  {detail.extractionStatus === 'failed' ? (
                    <AlertTriangle className="w-3 h-3" />
                  ) : (
                    <CheckCircle2 className="w-3 h-3" />
                  )}
                  {detail.extractionStatus === 'failed' ? 'Failed' : 'Extracted'}
                </span>
              </div>
            )}
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close inspector"
            className="p-2 rounded-lg text-slate-400 hover:text-slate-700 dark:hover:text-[#F0F3F6] hover:bg-slate-100 dark:hover:bg-[#20262E]"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {/* Action Toolbar */}
        {detail && (
          <div className="flex flex-wrap items-center gap-2">
            {onPracticeMaterial && (
              <button
                type="button"
                disabled={detail.concepts.length === 0 || isBusy !== null}
                onClick={() => {
                  onPracticeMaterial(subjectId, detail.id);
                  onClose();
                }}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold bg-slate-900 dark:bg-[#A8B5C4] text-white dark:text-[#171B21] disabled:opacity-40"
              >
                <ClipboardCheck className="w-3.5 h-3.5" />
                <span>Practice This Document</span>
              </button>
            )}
            <input
              ref={replaceInputRef}
              type="file"
              accept=".pdf,.ppt,.pptx,.png,.jpg,.jpeg,.txt,.md"
              className="hidden"
              onChange={(e) => void handleFileSelected(e.target.files?.[0])}
            />
            <button
              type="button"
              disabled={isBusy !== null}
              onClick={() => replaceInputRef.current?.click()}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium border border-slate-300 dark:border-[#394553] text-slate-700 dark:text-[#F0F3F6] hover:border-slate-500 disabled:opacity-50"
            >
              {isBusy === 'replace' ? (
                <Loader2 className="w-3.5 h-3.5 animate-spin" />
              ) : (
                <Upload className="w-3.5 h-3.5" />
              )}
              <span>{isBusy === 'replace' ? 'Replacing...' : 'Replace File'}</span>
            </button>
            <button
              type="button"
              disabled={isBusy !== null}
              onClick={() => void handleReprocess()}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium border border-slate-300 dark:border-[#394553] text-slate-700 dark:text-[#F0F3F6] hover:border-slate-500 disabled:opacity-50"
            >
              {isBusy === 'reprocess' ? (
                <Loader2 className="w-3.5 h-3.5 animate-spin" />
              ) : (
                <RefreshCw className="w-3.5 h-3.5" />
              )}
              <span>{isBusy === 'reprocess' ? 'Reprocessing...' : 'Reprocess'}</span>
            </button>
            <button
              type="button"
              disabled={isBusy !== null}
              onClick={() => {
                onRequestDelete(subjectId, detail.id, detail.fileName);
                onClose();
              }}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium border border-rose-500/30 text-rose-600 dark:text-rose-300 hover:bg-rose-500/10 disabled:opacity-50"
            >
              <Trash2 className="w-3.5 h-3.5" />
              <span>Delete</span>
            </button>
          </div>
        )}

        {(error || detail?.extractionError) && (
          <div
            role="alert"
            className="p-3 rounded-xl bg-rose-500/10 border border-rose-500/30 text-xs text-rose-700 dark:text-rose-200 flex items-start gap-2"
          >
            <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5" />
            <span>{error || detail?.extractionError}</span>
          </div>
        )}

        {isLoading ? (
          <div className="py-12 flex items-center justify-center gap-2 text-xs text-slate-500 dark:text-[#A3ADBA]">
            <Loader2 className="w-4 h-4 animate-spin" />
            <span>Loading document details...</span>
          </div>
        ) : detail ? (
          <div className="flex-1 overflow-y-auto space-y-4 pr-1">
            <div>
              <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-500 dark:text-[#A8B5C4] mb-2">
                Extracted Concepts ({detail.concepts.length})
              </h3>
              {detail.concepts.length === 0 ? (
                <p className="text-xs text-slate-500 dark:text-[#A3ADBA]">
                  No concepts extracted from this document yet. Try Reprocess or Replace File.
                </p>
              ) : (
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                  {detail.concepts.map((c) => (
                    <div
                      key={c.id}
                      className="p-3 rounded-xl bg-slate-50 dark:bg-[#20262E] border border-slate-200 dark:border-[#394553] text-xs space-y-1"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-semibold text-slate-900 dark:text-[#F0F3F6] truncate">
                          {c.name}
                        </span>
                        <span className="text-[10px] uppercase text-slate-500 dark:text-[#8E9BAA] shrink-0">
                          {c.difficulty}
                        </span>
                      </div>
                      <p className="text-[11px] text-slate-600 dark:text-[#A3ADBA] line-clamp-2">
                        {c.summary}
                      </p>
                    </div>
                  ))}
                </div>
              )}
            </div>

            <div>
              <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-500 dark:text-[#A8B5C4] mb-2">
                Extracted Text ({detail.totalChars ?? detail.extractedText.length} chars)
              </h3>
              <pre className="p-3.5 rounded-xl bg-slate-50 dark:bg-[#20262E] border border-slate-200 dark:border-[#394553] text-xs text-slate-700 dark:text-[#CFD6E0] whitespace-pre-wrap font-sans max-h-56 overflow-y-auto">
                {detail.extractedText || 'No extracted text stored for this document.'}
              </pre>
            </div>
          </div>
        ) : null}
      </div>
    </div>
  );
}

import {
  AlertTriangle,
  ArrowRight,
  BookOpen,
  CalendarClock,
  CheckCircle2,
  ClipboardCheck,
  Loader2,
  Pause,
  Play,
  RotateCcw,
  Sparkles,
  Trophy,
  Volume2,
  VolumeX,
  XCircle,
} from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import type { AssessmentQuestion, AssessmentRecord, Subject, SupportedLanguage } from '../types/learning';
import { fetchSubjectsApi, generateSubjectAssessment, submitSubjectAssessment } from '../utils/apiClient';
import {
  LANGUAGE_OPTIONS,
  pauseSpeaking,
  resumeSpeaking,
  speakTextInLanguage,
  stopSpeaking,
} from '../utils/voiceEngine';
import { AssessmentReviewView } from './AssessmentReviewView';

interface PracticeZoneViewProps {
  subjects: Subject[];
  activeSubjectId: string;
  initialConceptId?: string;
  initialDocumentId?: string;
  activeReviewAssessmentId?: string | null;
  language: SupportedLanguage;
  onChangeSubject: (subjectId: string) => void;
  onUpdateSubject: (updated: Subject) => void;
  onOpenRevision: (subjectId: string, conceptId: string) => void;
  onOpenStudy: (subjectId: string, conceptId: string) => void;
  onOpenAssessmentReview: (assessmentId: string) => void;
  onCloseAssessmentReview: () => void;
  onReturnToDashboard: () => void;
}

export function PracticeZoneView({
  subjects,
  activeSubjectId,
  initialConceptId,
  initialDocumentId,
  activeReviewAssessmentId,
  language,
  onChangeSubject,
  onUpdateSubject,
  onOpenRevision,
  onOpenStudy,
  onOpenAssessmentReview,
  onCloseAssessmentReview,
  onReturnToDashboard,
}: PracticeZoneViewProps) {
  const activeSubject = subjects.find((s) => s.id === activeSubjectId) ?? subjects[0];
  const [scopeMode, setScopeMode] = useState<'subject' | 'document' | 'chapter' | 'concept'>(
    initialConceptId ? 'concept' : initialDocumentId ? 'document' : 'subject'
  );
  const [selectedDocumentId, setSelectedDocumentId] = useState<string>(initialDocumentId ?? '');
  const [selectedChapterId, setSelectedChapterId] = useState<string>('');
  const [selectedConceptId, setSelectedConceptId] = useState<string>(initialConceptId ?? '');
  const [questionCount, setQuestionCount] = useState<number>(4);

  const [pendingQuiz, setPendingQuiz] = useState<{
    id: string;
    title: string;
    questions: AssessmentQuestion[];
  } | null>(null);
  const [answers, setAnswers] = useState<Record<string, number>>({});
  const [completedRecord, setCompletedRecord] = useState<AssessmentRecord | null>(null);
  const [isGenerating, setIsGenerating] = useState(false);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [playbackState, setPlaybackState] = useState<'idle' | 'speaking' | 'paused'>('idle');
  const [voiceMetaLabel, setVoiceMetaLabel] = useState('');
  const [voiceFeedbackError, setVoiceFeedbackError] = useState('');
  const [error, setError] = useState('');
  const quizStartedAtRef = useRef<number | null>(null);

  useEffect(() => {
    if (initialConceptId) {
      setScopeMode('concept');
      setSelectedConceptId(initialConceptId);
    }
  }, [initialConceptId]);

  useEffect(() => {
    if (initialDocumentId) {
      setScopeMode('document');
      setSelectedDocumentId(initialDocumentId);
    }
  }, [initialDocumentId]);

  useEffect(() => {
    setPendingQuiz(null);
    setAnswers({});
    setCompletedRecord(null);
    setError('');
    setPlaybackState('idle');
    setVoiceMetaLabel('');
    stopSpeaking();
    if (activeSubject) {
      setSelectedDocumentId((prev) =>
        activeSubject.materials.some((m) => m.id === prev)
          ? prev
          : activeSubject.materials[0]?.id ?? ''
      );
      setSelectedChapterId((prev) =>
        activeSubject.chapters.some((ch) => ch.id === prev)
          ? prev
          : activeSubject.chapters[0]?.id ?? ''
      );
      setSelectedConceptId((prev) =>
        activeSubject.concepts.some((c) => c.id === prev)
          ? prev
          : activeSubject.concepts[0]?.id ?? ''
      );
    } else {
      setSelectedDocumentId('');
      setSelectedChapterId('');
      setSelectedConceptId('');
    }
    return () => stopSpeaking();
  }, [activeSubject?.id]);

  // Keep selected filters synchronized whenever documents, chapters, or concepts change within activeSubject
  useEffect(() => {
    if (!activeSubject) return;
    setSelectedDocumentId((prev) =>
      prev && activeSubject.materials.some((m) => m.id === prev)
        ? prev
        : activeSubject.materials[0]?.id ?? ''
    );
    setSelectedChapterId((prev) =>
      prev && activeSubject.chapters.some((ch) => ch.id === prev)
        ? prev
        : activeSubject.chapters[0]?.id ?? ''
    );
    setSelectedConceptId((prev) =>
      prev && activeSubject.concepts.some((c) => c.id === prev)
        ? prev
        : activeSubject.concepts[0]?.id ?? ''
    );
  }, [activeSubject?.materials, activeSubject?.chapters, activeSubject?.concepts]);

  if (activeReviewAssessmentId) {
    let matchedInitial: AssessmentRecord | null = null;
    for (const s of subjects) {
      const found = s.assessments.find((a) => a.id === activeReviewAssessmentId);
      if (found) {
        matchedInitial = found;
        break;
      }
    }
    return (
      <AssessmentReviewView
        assessmentId={activeReviewAssessmentId}
        initialRecord={matchedInitial}
        subjects={subjects}
        language={language}
        onBackToPractice={onCloseAssessmentReview}
        onReturnToDashboard={onReturnToDashboard}
        onOpenStudy={onOpenStudy}
        onOpenRevision={onOpenRevision}
      />
    );
  }

  if (!activeSubject) {
    return (
      <div className="cb-steel-card rounded-2xl p-10 text-center text-sm text-slate-600 dark:text-[#A3ADBA]">
        Add or upload a subject first to launch Practice Zone sessions.
      </div>
    );
  }

  const scopedConcepts =
    scopeMode === 'document' && selectedDocumentId
      ? activeSubject.concepts.filter((c) => c.documentId === selectedDocumentId)
      : scopeMode === 'chapter' && selectedChapterId
        ? activeSubject.concepts.filter((c) => c.chapterId === selectedChapterId)
        : scopeMode === 'concept' && selectedConceptId
          ? activeSubject.concepts.filter((c) => c.id === selectedConceptId)
          : activeSubject.concepts;

  async function handleStartQuiz() {
    if (isGenerating) return;
    let workingSubject = activeSubject;
    let workingConcepts = scopedConcepts;

    if (workingConcepts.length === 0) {
      try {
        const freshSubjects = await fetchSubjectsApi();
        const refreshed = freshSubjects.find((s) => s.id === activeSubject.id);
        if (refreshed) {
          onUpdateSubject(refreshed);
          workingSubject = refreshed;
          workingConcepts =
            scopeMode === 'document' && selectedDocumentId
              ? refreshed.concepts.filter((c) => c.documentId === selectedDocumentId)
              : scopeMode === 'chapter' && selectedChapterId
                ? refreshed.concepts.filter((c) => c.chapterId === selectedChapterId)
                : scopeMode === 'concept' && selectedConceptId
                  ? refreshed.concepts.filter((c) => c.id === selectedConceptId)
                  : refreshed.concepts;
        }
      } catch {
        // Ignore silent sync error and fall through to validation message
      }
    }

    if (workingConcepts.length === 0) {
      setError(
        scopeMode === 'document' && selectedDocumentId
          ? 'The selected document has no extracted concepts yet. Reprocess or add concepts before generating practice questions.'
          : 'Add or extract at least one concept before generating practice questions.'
      );
      return;
    }

    setError('');
    setCompletedRecord(null);
    setAnswers({});
    setIsGenerating(true);

    const activeDoc =
      scopeMode === 'document' && selectedDocumentId
        ? workingSubject.materials.find((m) => m.id === selectedDocumentId)
        : undefined;

    try {
      const res = await generateSubjectAssessment({
        subjectId: workingSubject.id,
        subjectName: workingSubject.name,
        category: workingSubject.category,
        level: workingSubject.level,
        concepts: workingConcepts,
        documentId: scopeMode === 'document' && selectedDocumentId ? selectedDocumentId : undefined,
        chapterId: scopeMode === 'chapter' ? selectedChapterId : undefined,
        conceptId: scopeMode === 'concept' ? selectedConceptId : undefined,
        language,
        materialSummary: activeDoc
          ? activeDoc.summary
          : workingSubject.materials.map((m) => m.summary).join(' '),
        count: questionCount,
      });

      setPendingQuiz({
        id: res.id || `quiz-${Date.now()}`,
        title: res.title,
        questions: res.questions,
      });
      quizStartedAtRef.current = Date.now();
    } catch (err) {
      setError(
        err instanceof Error ? err.message : 'Unable to generate assessment questions.'
      );
    } finally {
      setIsGenerating(false);
    }
  }

  async function handleSubmitQuiz() {
    if (!pendingQuiz || isSubmitting) return;
    setError('');
    setIsSubmitting(true);

    try {
      const elapsedSec = quizStartedAtRef.current
        ? Math.max(1, Math.round((Date.now() - quizStartedAtRef.current) / 1000))
        : undefined;
      const { assessment, subject } = await submitSubjectAssessment({
        subjectId: activeSubject.id,
        assessmentId: pendingQuiz.id,
        title: pendingQuiz.title,
        documentId: scopeMode === 'document' && selectedDocumentId ? selectedDocumentId : undefined,
        questions: pendingQuiz.questions,
        answers,
        timeTakenSeconds: elapsedSec,
      });

      onUpdateSubject(subject);
      setCompletedRecord(assessment);
      setPendingQuiz(null);
      quizStartedAtRef.current = null;
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to submit assessment.');
    } finally {
      setIsSubmitting(false);
    }
  }

  const answeredCount = pendingQuiz
    ? pendingQuiz.questions.filter((q) => typeof answers[q.id] === 'number').length
    : 0;

  return (
    <div className="space-y-6">
      {/* Header & Session Configurator */}
      <div className="cb-steel-card rounded-2xl p-6 space-y-5">
        <div className="flex flex-col lg:flex-row lg:items-end justify-between gap-4 border-b border-slate-200 dark:border-[#394553] pb-4">
          <div>
            <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-500 dark:text-[#A8B5C4]">
              Diagnostic Quizzes &amp; Adaptive Practice ({LANGUAGE_OPTIONS[language].label})
            </p>
            <h1 className="font-display text-2xl sm:text-3xl font-bold text-slate-900 dark:text-[#F0F3F6] mt-0.5">
              Practice Zone
            </h1>
            <p className="text-xs sm:text-sm text-slate-600 dark:text-[#A3ADBA] mt-1">
              Answer keys are strictly withheld until submission. Results update concept mastery, detect weak spots, and schedule revisions.
            </p>
          </div>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-3 items-end">
          <div>
            <label className="block text-[11px] font-medium text-slate-600 dark:text-[#A3ADBA] mb-1">
              Subject
            </label>
            <select
              value={activeSubject.id}
              onChange={(e) => onChangeSubject(e.target.value)}
              className="w-full px-3 py-2 text-xs bg-white dark:bg-[#171B21] border border-slate-300 dark:border-[#394553] text-slate-900 dark:text-[#F0F3F6] rounded-lg"
            >
              {subjects.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.name}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label className="block text-[11px] font-medium text-slate-600 dark:text-[#A3ADBA] mb-1">
              Practice Mode
            </label>
            <select
              value={scopeMode}
              onChange={(e) =>
                setScopeMode(e.target.value as 'subject' | 'document' | 'chapter' | 'concept')
              }
              className="w-full px-3 py-2 text-xs bg-white dark:bg-[#171B21] border border-slate-300 dark:border-[#394553] text-slate-900 dark:text-[#F0F3F6] rounded-lg"
            >
              <option value="subject">Full Subject Quiz</option>
              <option value="document">Document-Based Practice</option>
              <option value="chapter">Chapter-Based Practice</option>
              <option value="concept">Concept-Based Practice</option>
            </select>
          </div>

          <div>
            {scopeMode === 'document' ? (
              <>
                <label className="block text-[11px] font-medium text-slate-600 dark:text-[#A3ADBA] mb-1">
                  Target Document
                </label>
                <select
                  value={selectedDocumentId}
                  onChange={(e) => setSelectedDocumentId(e.target.value)}
                  className="w-full px-3 py-2 text-xs bg-white dark:bg-[#171B21] border border-slate-300 dark:border-[#394553] text-slate-900 dark:text-[#F0F3F6] rounded-lg"
                >
                  {activeSubject.materials.length === 0 ? (
                    <option value="">No uploaded documents</option>
                  ) : (
                    activeSubject.materials.map((m) => (
                      <option key={m.id} value={m.id}>
                        {m.fileName} ({m.conceptCount ?? activeSubject.concepts.filter((c) => c.documentId === m.id).length})
                      </option>
                    ))
                  )}
                </select>
              </>
            ) : scopeMode === 'chapter' ? (
              <>
                <label className="block text-[11px] font-medium text-slate-600 dark:text-[#A3ADBA] mb-1">
                  Target Chapter
                </label>
                <select
                  value={selectedChapterId}
                  onChange={(e) => setSelectedChapterId(e.target.value)}
                  className="w-full px-3 py-2 text-xs bg-white dark:bg-[#171B21] border border-slate-300 dark:border-[#394553] text-slate-900 dark:text-[#F0F3F6] rounded-lg"
                >
                  {activeSubject.chapters.length === 0 ? (
                    <option value="">All Chapters</option>
                  ) : (
                    activeSubject.chapters.map((ch) => (
                      <option key={ch.id} value={ch.id}>
                        {ch.title}
                      </option>
                    ))
                  )}
                </select>
              </>
            ) : scopeMode === 'concept' ? (
              <>
                <label className="block text-[11px] font-medium text-slate-600 dark:text-[#A3ADBA] mb-1">
                  Target Concept
                </label>
                <select
                  value={selectedConceptId}
                  onChange={(e) => setSelectedConceptId(e.target.value)}
                  className="w-full px-3 py-2 text-xs bg-white dark:bg-[#171B21] border border-slate-300 dark:border-[#394553] text-slate-900 dark:text-[#F0F3F6] rounded-lg"
                >
                  {activeSubject.concepts.map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.name}
                    </option>
                  ))}
                </select>
              </>
            ) : (
              <div>
                <label className="block text-[11px] font-medium text-slate-600 dark:text-[#A3ADBA] mb-1">
                  Mapped Concepts
                </label>
                <div className="px-3 py-2 text-xs rounded-lg bg-slate-50 dark:bg-[#20262E] border border-slate-200 dark:border-[#394553] text-slate-600 dark:text-[#A8B5C4]">
                  {activeSubject.concepts.length} concept(s) across {activeSubject.materials.length} doc(s)
                </div>
              </div>
            )}
          </div>

          <div>
            <label className="block text-[11px] font-medium text-slate-600 dark:text-[#A3ADBA] mb-1">
              Question Count
            </label>
            <select
              value={questionCount}
              onChange={(e) => setQuestionCount(Number(e.target.value))}
              className="w-full px-3 py-2 text-xs bg-white dark:bg-[#171B21] border border-slate-300 dark:border-[#394553] text-slate-900 dark:text-[#F0F3F6] rounded-lg"
            >
              <option value={3}>3 Questions</option>
              <option value={4}>4 Questions</option>
              <option value={6}>6 Questions</option>
              <option value={8}>8 Questions</option>
            </select>
          </div>

          <button
            type="button"
            disabled={isGenerating}
            onClick={handleStartQuiz}
            data-testid="generate-practice-btn"
            className="inline-flex items-center justify-center gap-2 px-4 py-2.5 rounded-xl text-xs font-semibold bg-slate-900 hover:bg-slate-800 dark:bg-[#A8B5C4] dark:hover:bg-[#F0F3F6] text-white dark:text-[#171B21] disabled:opacity-50"
          >
            {isGenerating ? (
              <>
                <Loader2 className="w-4 h-4 animate-spin" />
                <span>Generating...</span>
              </>
            ) : (
              <>
                <Sparkles className="w-4 h-4" />
                <span>Start Session</span>
              </>
            )}
          </button>
        </div>

        {error && (
          <div role="alert" className="p-3 rounded-xl bg-rose-500/10 border border-rose-500/30 text-xs text-rose-700 dark:text-rose-200 flex items-center gap-2">
            <AlertTriangle className="w-4 h-4 shrink-0" />
            <span>{error}</span>
          </div>
        )}
      </div>

      {/* Active Quiz Questions */}
      {pendingQuiz && (
        <section className="cb-steel-card rounded-2xl p-6 space-y-6" data-testid="active-quiz-panel">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 dark:border-[#394553] pb-4">
            <div>
              <h2 className="font-display text-lg font-bold text-slate-900 dark:text-[#F0F3F6]">
                {pendingQuiz.title}
              </h2>
              <p className="text-xs text-slate-500 dark:text-[#A3ADBA]">
                {answeredCount} of {pendingQuiz.questions.length} answered · Answers verified server-side on submit
              </p>
            </div>
            <button
              type="button"
              disabled={isSubmitting || answeredCount === 0}
              onClick={handleSubmitQuiz}
              data-testid="submit-quiz-btn"
              className="inline-flex items-center gap-2 px-5 py-2.5 rounded-xl text-xs font-semibold bg-emerald-600 hover:bg-emerald-500 text-white disabled:opacity-45"
            >
              {isSubmitting ? <Loader2 className="w-4 h-4 animate-spin" /> : <ClipboardCheck className="w-4 h-4" />}
              <span>Submit Answers</span>
            </button>
          </div>

          <div className="space-y-5">
            {pendingQuiz.questions.map((q, qIdx) => (
              <div
                key={q.id}
                className="p-4 sm:p-5 rounded-xl bg-slate-50 dark:bg-[#20262E] border border-slate-200 dark:border-[#394553] space-y-3"
              >
                <div className="text-sm font-semibold text-slate-900 dark:text-[#F0F3F6]">
                  <span className="font-mono text-xs text-slate-400 mr-2">Q{qIdx + 1}.</span>
                  {q.prompt}
                </div>
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                  {q.options.map((opt, oIdx) => {
                    const checked = answers[q.id] === oIdx;
                    return (
                      <button
                        key={oIdx}
                        type="button"
                        onClick={() => setAnswers((prev) => ({ ...prev, [q.id]: oIdx }))}
                        className={`text-left px-3.5 py-2.5 rounded-xl text-xs sm:text-sm border transition-all ${
                          checked
                            ? 'bg-slate-900 text-white dark:bg-[#36414F] dark:text-[#F0F3F6] border-slate-900 dark:border-[#A8B5C4]'
                            : 'bg-white dark:bg-[#171B21] border-slate-200 dark:border-[#394553] text-slate-700 dark:text-[#F0F3F6] hover:border-slate-400 dark:hover:border-[#536273]'
                        }`}
                      >
                        <span className="font-mono text-xs mr-2 opacity-70">
                          {String.fromCharCode(65 + oIdx)}.
                        </span>
                        <span>{opt}</span>
                      </button>
                    );
                  })}
                </div>
              </div>
            ))}
          </div>
        </section>
      )}

      {/* Evaluation Score Summary, Weak Concept Detection, & Explanations */}
      {completedRecord && (
        <section className="cb-steel-card rounded-2xl p-6 space-y-6" data-testid="quiz-results-panel">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 border-b border-slate-200 dark:border-[#394553] pb-5">
            <div className="flex items-center gap-3">
              <div className="w-12 h-12 rounded-2xl bg-emerald-500/15 border border-emerald-500/30 flex items-center justify-center">
                <Trophy className="w-6 h-6 text-emerald-500" />
              </div>
              <div>
                <h2 className="font-display text-xl font-bold text-slate-900 dark:text-[#F0F3F6]">
                  {completedRecord.title} — Score: {completedRecord.scorePercent ?? 0}%
                </h2>
                <p className="text-xs text-slate-600 dark:text-[#A3ADBA] mt-0.5">
                  {completedRecord.misconceptionAnalysis || 'Assessment evaluated deterministically.'}
                </p>
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-2 shrink-0">
              <button
                type="button"
                data-testid="open-full-review-btn"
                onClick={() => onOpenAssessmentReview(completedRecord.id)}
                className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl text-xs font-semibold bg-slate-900 hover:bg-slate-800 dark:bg-[#35BFA0] dark:hover:bg-[#47d1b2] text-white dark:text-[#171B21]"
              >
                <span>Open Full Review Page</span>
                <ArrowRight className="w-3.5 h-3.5" />
              </button>
              <button
                type="button"
                onClick={() => {
                  setVoiceFeedbackError('');
                  const summarySpeech = [
                    `${completedRecord.title}. Score ${completedRecord.scorePercent ?? 0} percent.`,
                    completedRecord.misconceptionAnalysis || '',
                    ...completedRecord.questions
                      .slice(0, 3)
                      .map((q) => (q.explanation ? q.explanation : '')),
                  ]
                    .filter(Boolean)
                    .join(' ');
                  speakTextInLanguage(summarySpeech, language, {
                    onStart: (source, meta) => {
                      setPlaybackState('speaking');
                      setVoiceMetaLabel(
                        `${meta?.languageBcp47 || LANGUAGE_OPTIONS[language].bcp47} · ${
                          meta?.voiceUsed || (source === 'server' ? 'Google Cloud TTS' : 'Browser Voice')
                        }`
                      );
                    },
                    onPause: () => setPlaybackState('paused'),
                    onResume: () => setPlaybackState('speaking'),
                    onEnd: () => {
                      setPlaybackState('idle');
                    },
                    onError: (msg) => {
                      setPlaybackState('idle');
                      setVoiceFeedbackError(msg);
                    },
                  });
                }}
                className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl text-xs font-medium border border-slate-300 dark:border-[#394553] bg-white dark:bg-[#20262E] text-slate-800 dark:text-[#F0F3F6] hover:border-[#35BFA0]"
              >
                {playbackState === 'idle' ? <Volume2 className="w-3.5 h-3.5" /> : <RotateCcw className="w-3.5 h-3.5" />}
                <span>{playbackState === 'idle' ? `Read Feedback (${LANGUAGE_OPTIONS[language].shortTag})` : 'Replay'}</span>
              </button>
              {playbackState === 'speaking' && (
                <button
                  type="button"
                  onClick={() => {
                    if (pauseSpeaking()) setPlaybackState('paused');
                  }}
                  className="inline-flex items-center gap-1 px-3 py-2 rounded-xl text-xs font-medium border border-[#35BFA0]/40 text-[#35BFA0]"
                >
                  <Pause className="w-3.5 h-3.5" /> Pause
                </button>
              )}
              {playbackState === 'paused' && (
                <button
                  type="button"
                  onClick={() => {
                    if (resumeSpeaking()) setPlaybackState('speaking');
                  }}
                  className="inline-flex items-center gap-1 px-3 py-2 rounded-xl text-xs font-medium border border-[#35BFA0]/40 text-[#35BFA0]"
                >
                  <Play className="w-3.5 h-3.5" /> Resume
                </button>
              )}
              {playbackState !== 'idle' && (
                <button
                  type="button"
                  onClick={() => {
                    stopSpeaking();
                    setPlaybackState('idle');
                    setVoiceMetaLabel('');
                  }}
                  className="inline-flex items-center gap-1 px-3 py-2 rounded-xl text-xs font-medium border border-rose-500/40 text-rose-500"
                >
                  <VolumeX className="w-3.5 h-3.5" /> Stop
                </button>
              )}
            </div>
          </div>

          {voiceMetaLabel && (
            <div className="text-[11px] font-mono text-[#19997C] dark:text-[#35BFA0]">
              Audio voice active: {voiceMetaLabel}
            </div>
          )}

          {voiceFeedbackError && (
            <div className="p-2.5 rounded-lg bg-amber-500/10 border border-amber-500/30 text-xs text-amber-800 dark:text-amber-200">
              {voiceFeedbackError}
            </div>
          )}

          {/* Weak Concept Detection & Recommended Revision */}
          {completedRecord.weakConceptIds.length > 0 && (
            <div className="rounded-xl bg-amber-500/10 border border-amber-500/30 p-4 space-y-3">
              <div className="text-xs font-semibold text-amber-800 dark:text-amber-200">
                Weak Concepts Detected — Recommended Revision
              </div>
              <div className="flex flex-wrap gap-2">
                {completedRecord.weakConceptIds.map((cid) => {
                  const concept = activeSubject.concepts.find((c) => c.id === cid);
                  if (!concept) return null;
                  return (
                    <div
                      key={cid}
                      className="flex items-center gap-2 px-3 py-1.5 rounded-lg bg-white dark:bg-[#20262E] border border-amber-500/30 text-xs"
                    >
                      <span className="font-semibold text-slate-900 dark:text-[#F0F3F6]">
                        {concept.name}
                      </span>
                      <button
                        type="button"
                        onClick={() => onOpenStudy(activeSubject.id, concept.id)}
                        className="inline-flex items-center gap-1 text-[11px] font-medium text-sky-600 dark:text-sky-400 hover:underline"
                      >
                        <BookOpen className="w-3 h-3" /> Study
                      </button>
                      <button
                        type="button"
                        onClick={() => onOpenRevision(activeSubject.id, concept.id)}
                        className="inline-flex items-center gap-1 text-[11px] font-medium text-amber-700 dark:text-amber-300 hover:underline"
                      >
                        <CalendarClock className="w-3 h-3" /> Plan
                      </button>
                    </div>
                  );
                })}
              </div>
            </div>
          )}

          {/* Question-by-Question Immediate Feedback & Explanations */}
          <div className="space-y-3">
            {completedRecord.questions.map((q, idx) => {
              const isCorrect =
                typeof q.selectedIndex === 'number' && q.selectedIndex === q.correctIndex;
              return (
                <div
                  key={q.id}
                  className={`p-4 rounded-xl border space-y-2 ${
                    isCorrect
                      ? 'bg-emerald-500/5 border-emerald-500/30'
                      : 'bg-rose-500/5 border-rose-500/30'
                  }`}
                >
                  <div className="flex items-start justify-between gap-2">
                    <div className="text-xs sm:text-sm font-semibold text-slate-900 dark:text-[#F0F3F6]">
                      Q{idx + 1}. {q.prompt}
                    </div>
                    {isCorrect ? (
                      <CheckCircle2 className="w-4 h-4 text-emerald-500 shrink-0" />
                    ) : (
                      <XCircle className="w-4 h-4 text-rose-500 shrink-0" />
                    )}
                  </div>
                  <div className="text-xs text-slate-600 dark:text-[#A3ADBA] space-y-1">
                    <div>
                      Your answer:{' '}
                      <strong>
                        {typeof q.selectedIndex === 'number' ? q.options[q.selectedIndex] : 'Unanswered'}
                      </strong>
                      {!isCorrect && typeof q.correctIndex === 'number' && (
                        <>
                          {' '}
                          · Correct: <strong className="text-emerald-600 dark:text-emerald-400">{q.options[q.correctIndex]}</strong>
                        </>
                      )}
                    </div>
                    {q.explanation && <p className="pt-0.5 text-slate-700 dark:text-[#F0F3F6]">{q.explanation}</p>}
                  </div>
                </div>
              );
            })}
          </div>
        </section>
      )}

      {/* Recent Assessments History */}
      {activeSubject.assessments.length > 0 && !pendingQuiz && (
        <section className="cb-steel-card rounded-2xl p-6 space-y-3">
          <h2 className="font-display text-base font-semibold text-slate-900 dark:text-[#F0F3F6]">
            Completed Assessment History ({activeSubject.assessments.length})
          </h2>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
            {activeSubject.assessments.map((a) => (
              <div
                key={a.id}
                className="p-4 rounded-xl bg-slate-50 dark:bg-[#20262E] border border-slate-200 dark:border-[#394553] flex items-center justify-between gap-3"
              >
                <div className="min-w-0">
                  <div className="text-xs font-semibold text-slate-900 dark:text-[#F0F3F6] truncate">
                    {a.title}
                  </div>
                  <div className="text-[11px] text-slate-500 dark:text-[#A3ADBA]">
                    {a.questions.length} Qs · {a.completedAt?.slice(0, 10) || a.createdAt.slice(0, 10)}
                  </div>
                </div>
                <div className="flex items-center gap-2 shrink-0">
                  <span className="font-mono text-sm font-bold text-slate-900 dark:text-[#F0F3F6]">
                    {a.scorePercent ?? 0}%
                  </span>
                  <button
                    type="button"
                    data-testid={`review-assessment-btn-${a.id}`}
                    onClick={() => onOpenAssessmentReview(a.id)}
                    className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg text-xs font-semibold bg-white dark:bg-[#171B21] border border-slate-300 dark:border-[#394553] text-slate-800 dark:text-[#F0F3F6] hover:border-[#35BFA0]"
                  >
                    <span>Review</span>
                    <ArrowRight className="w-3 h-3" />
                  </button>
                </div>
              </div>
            ))}
          </div>
        </section>
      )}
    </div>
  );
}

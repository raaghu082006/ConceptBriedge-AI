import {
  AlertTriangle,
  ArrowLeft,
  ArrowRight,
  BarChart3,
  BookOpen,
  CalendarClock,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Clock,
  FileText,
  LayoutDashboard,
  ListChecks,
  Loader2,
  MinusCircle,
  Pause,
  Play,
  RotateCcw,
  Trophy,
  Volume2,
  VolumeX,
  XCircle,
} from 'lucide-react';
import { useEffect, useState } from 'react';
import type {
  AssessmentQuestion,
  AssessmentRecord,
  Subject,
  SupportedLanguage,
} from '../types/learning';
import { fetchAssessmentReviewApi } from '../utils/apiClient';
import {
  LANGUAGE_OPTIONS,
  pauseSpeaking,
  resumeSpeaking,
  speakTextInLanguage,
  stopSpeaking,
} from '../utils/voiceEngine';

interface AssessmentReviewViewProps {
  assessmentId: string;
  initialRecord?: AssessmentRecord | null;
  subjects: Subject[];
  language: SupportedLanguage;
  onBackToPractice: () => void;
  onReturnToDashboard: () => void;
  onOpenStudy: (subjectId: string, conceptId: string) => void;
  onOpenRevision: (subjectId: string, conceptId: string) => void;
}

function formatDuration(seconds?: number | null): string {
  if (typeof seconds !== 'number' || Number.isNaN(seconds) || seconds <= 0) {
    return 'Not recorded';
  }
  const mins = Math.floor(seconds / 60);
  const secs = seconds % 60;
  if (mins === 0) return `${secs}s`;
  return `${mins}m ${secs}s`;
}

function getQuestionStatus(
  q: AssessmentQuestion
): 'correct' | 'incorrect' | 'unanswered' {
  if (q.status === 'correct' || q.status === 'incorrect' || q.status === 'unanswered') {
    return q.status;
  }
  if (typeof q.selectedIndex !== 'number') return 'unanswered';
  if (typeof q.correctIndex === 'number') {
    return q.selectedIndex === q.correctIndex ? 'correct' : 'incorrect';
  }
  return 'unanswered';
}

export function AssessmentReviewView({
  assessmentId,
  initialRecord,
  subjects,
  language,
  onBackToPractice,
  onReturnToDashboard,
  onOpenStudy,
  onOpenRevision,
}: AssessmentReviewViewProps) {
  const [record, setRecord] = useState<AssessmentRecord | null>(initialRecord ?? null);
  const [loading, setLoading] = useState<boolean>(true);
  const [loadError, setLoadError] = useState<string>('');
  const [currentIdx, setCurrentIdx] = useState<number>(0);
  const [viewMode, setViewMode] = useState<'single' | 'all'>('single');
  const [playbackState, setPlaybackState] = useState<'idle' | 'speaking' | 'paused'>('idle');
  const [speakingQuestionId, setSpeakingQuestionId] = useState<string | null>(null);
  const [voiceMetaLabel, setVoiceMetaLabel] = useState<string>('');
  const [voiceError, setVoiceError] = useState<string>('');

  useEffect(() => {
    let active = true;
    setLoading(true);
    setLoadError('');
    setCurrentIdx(0);
    stopSpeaking();

    void fetchAssessmentReviewApi(assessmentId)
      .then((loaded) => {
        if (active) setRecord(loaded);
      })
      .catch((err) => {
        if (active) {
          if (!initialRecord || String(err).toLowerCase().includes('access denied')) {
            setRecord(null);
            setLoadError(
              err instanceof Error
                ? err.message
                : 'Unable to load assessment review from backend.'
            );
          }
        }
      })
      .finally(() => {
        if (active) setLoading(false);
      });

    return () => {
      active = false;
      stopSpeaking();
    };
  }, [assessmentId, initialRecord]);

  function handleSpeakText(text: string, questionId: string | null = null) {
    setVoiceError('');
    setSpeakingQuestionId(questionId);
    speakTextInLanguage(text, language, {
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
        setSpeakingQuestionId(null);
      },
      onError: (msg) => {
        setPlaybackState('idle');
        setSpeakingQuestionId(null);
        setVoiceError(msg);
      },
    });
  }

  if (loading && !record) {
    return (
      <div
        data-testid="assessment-review-loading"
        className="cb-steel-card rounded-2xl p-10 flex flex-col items-center justify-center gap-3 text-xs sm:text-sm text-slate-600 dark:text-[#A3ADBA]"
      >
        <Loader2 className="w-6 h-6 animate-spin text-[#35BFA0]" />
        <span>Loading verified assessment review from backend...</span>
      </div>
    );
  }

  if (loadError || !record) {
    return (
      <div
        data-testid="assessment-review-error"
        className="cb-steel-card rounded-2xl p-8 max-w-2xl mx-auto text-center space-y-4"
      >
        <AlertTriangle className="w-8 h-8 text-rose-500 mx-auto" />
        <h2 className="font-display text-xl font-bold text-slate-900 dark:text-[#F0F3F6]">
          Assessment Review Unavailable
        </h2>
        <p className="text-xs sm:text-sm text-slate-600 dark:text-[#A3ADBA]">
          {loadError || 'Completed assessment record could not be loaded.'}
        </p>
        <div className="flex flex-wrap items-center justify-center gap-3 pt-2">
          <button
            type="button"
            onClick={onBackToPractice}
            className="inline-flex items-center gap-2 px-4 py-2.5 rounded-xl text-xs font-semibold bg-slate-900 dark:bg-[#35BFA0] text-white dark:text-[#171B21]"
          >
            <ArrowLeft className="w-4 h-4" />
            <span>Back to Practice Zone</span>
          </button>
          <button
            type="button"
            onClick={onReturnToDashboard}
            className="inline-flex items-center gap-2 px-4 py-2.5 rounded-xl text-xs font-semibold border border-slate-300 dark:border-[#536273] text-slate-700 dark:text-[#F0F3F6]"
          >
            <LayoutDashboard className="w-4 h-4" />
            <span>Return to Dashboard</span>
          </button>
        </div>
      </div>
    );
  }

  const questions = record.questions || [];
  const totalCount = record.totalQuestions ?? questions.length;
  const derivedCounts = questions.reduce(
    (acc, q) => {
      const st = getQuestionStatus(q);
      acc[st] += 1;
      return acc;
    },
    { correct: 0, incorrect: 0, unanswered: 0 }
  );
  const correctCount = record.correctCount ?? derivedCounts.correct;
  const incorrectCount = record.incorrectCount ?? derivedCounts.incorrect;
  const unansweredCount = record.unansweredCount ?? derivedCounts.unanswered;
  const scorePercent =
    record.scorePercent ??
    (totalCount > 0 ? Math.round((correctCount / totalCount) * 100) : 0);

  const matchedSubject = subjects.find((s) => s.id === record.subjectId);
  const subjectName = record.subjectName || matchedSubject?.name || 'Study Subject';
  const chapterOrTopic = record.chapterOrTopic || subjectName;
  const completionDate = (record.completedAt || record.createdAt || '').slice(0, 10) || '—';
  const performanceStatus =
    record.performanceStatus ||
    (scorePercent >= 80
      ? 'Strong Mastery'
      : scorePercent >= 65
        ? 'Proficient'
        : scorePercent >= 45
          ? 'Needs Practice'
          : 'Foundational Review Needed');

  const topicBreakdown = record.topicBreakdown ?? [];
  const safeCurrentIdx = Math.max(0, Math.min(questions.length - 1, currentIdx));
  const displayedQuestions =
    viewMode === 'all'
      ? questions
      : questions.length > 0
        ? [questions[safeCurrentIdx]]
        : [];

  return (
    <div
      data-testid="dedicated-assessment-review-page"
      className="space-y-6 w-full min-w-0 max-w-full overflow-x-hidden"
    >
      {/* Top Action Strip */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            data-testid="review-back-to-practice"
            onClick={() => {
              stopSpeaking();
              onBackToPractice();
            }}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl text-xs font-semibold border border-slate-300 dark:border-[#536273] bg-white dark:bg-[#20262E] text-slate-800 dark:text-[#F0F3F6] hover:border-[#35BFA0]"
          >
            <ArrowLeft className="w-3.5 h-3.5" />
            <span>Back to Practice Zone</span>
          </button>
          <button
            type="button"
            data-testid="review-return-dashboard"
            onClick={() => {
              stopSpeaking();
              onReturnToDashboard();
            }}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl text-xs font-semibold border border-slate-300 dark:border-[#536273] bg-white dark:bg-[#20262E] text-slate-700 dark:text-[#A8B5C4] hover:border-[#35BFA0]"
          >
            <LayoutDashboard className="w-3.5 h-3.5" />
            <span>Return to Dashboard</span>
          </button>
        </div>

        {/* Read Aloud Summary Bar */}
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => {
              const summaryText = [
                `${record.title}. Subject ${subjectName}. Final score ${scorePercent} percent, ${correctCount} correct out of ${totalCount}.`,
                record.misconceptionAnalysis || '',
              ]
                .filter(Boolean)
                .join(' ');
              handleSpeakText(summaryText, null);
            }}
            className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl text-xs font-medium border border-slate-300 dark:border-[#536273] bg-white dark:bg-[#20262E] text-slate-800 dark:text-[#F0F3F6] hover:border-[#35BFA0]"
          >
            {playbackState === 'idle' || speakingQuestionId !== null ? (
              <Volume2 className="w-3.5 h-3.5 text-[#35BFA0]" />
            ) : (
              <RotateCcw className="w-3.5 h-3.5 text-[#35BFA0]" />
            )}
            <span>Read Summary ({LANGUAGE_OPTIONS[language].shortTag})</span>
          </button>
          {playbackState === 'speaking' && (
            <button
              type="button"
              onClick={() => {
                if (pauseSpeaking()) setPlaybackState('paused');
              }}
              className="inline-flex items-center gap-1 px-2.5 py-2 rounded-xl text-xs font-medium border border-[#35BFA0]/40 text-[#35BFA0]"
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
              className="inline-flex items-center gap-1 px-2.5 py-2 rounded-xl text-xs font-medium border border-[#35BFA0]/40 text-[#35BFA0]"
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
                setSpeakingQuestionId(null);
              }}
              className="inline-flex items-center gap-1 px-2.5 py-2 rounded-xl text-xs font-medium border border-rose-500/40 text-rose-500"
            >
              <VolumeX className="w-3.5 h-3.5" /> Stop
            </button>
          )}
        </div>
      </div>

      {voiceMetaLabel && (
        <div className="text-[11px] font-mono text-[#19997C] dark:text-[#35BFA0]">
          Audio active: {voiceMetaLabel}
        </div>
      )}
      {voiceError && (
        <div className="p-3 rounded-xl bg-amber-500/10 border border-amber-500/35 text-xs text-amber-800 dark:text-amber-200">
          {voiceError}
        </div>
      )}

      {/* Assessment Review Header */}
      <section className="cb-steel-card rounded-2xl p-5 sm:p-7 border border-slate-200 dark:border-[#394553] space-y-5">
        <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-4">
          <div className="space-y-1.5 min-w-0">
            <div className="flex flex-wrap items-center gap-2 text-xs text-slate-600 dark:text-[#A3ADBA]">
              <span className="font-semibold text-[#19997C] dark:text-[#35BFA0]">{subjectName}</span>
              <span>·</span>
              <span className="break-words">{chapterOrTopic}</span>
            </div>
            <h1 className="font-display text-2xl sm:text-3xl font-bold text-slate-950 dark:text-[#F0F3F6] break-words">
              {record.title}
            </h1>
            <div className="flex flex-wrap items-center gap-4 text-xs text-slate-500 dark:text-[#A3ADBA] pt-1">
              <span className="inline-flex items-center gap-1.5">
                <CalendarClock className="w-3.5 h-3.5" /> Completed {completionDate}
              </span>
              <span className="inline-flex items-center gap-1.5">
                <Clock className="w-3.5 h-3.5" /> Time taken: {formatDuration(record.timeTakenSeconds)}
              </span>
            </div>
          </div>

          <div className="flex items-center gap-3 self-start lg:self-center shrink-0">
            <div className="px-4 py-3 rounded-2xl bg-slate-50 dark:bg-[#171B21] border border-slate-200 dark:border-[#394553] text-right">
              <div className="text-[11px] uppercase tracking-wider text-slate-500 dark:text-[#A3ADBA]">
                Final Score
              </div>
              <div className="font-display text-2xl sm:text-3xl font-bold text-slate-950 dark:text-[#F0F3F6]">
                {scorePercent}%
              </div>
              <div className="text-[11px] font-semibold text-[#19997C] dark:text-[#35BFA0] flex items-center justify-end gap-1 mt-0.5">
                <Trophy className="w-3 h-3" /> {performanceStatus}
              </div>
            </div>
          </div>
        </div>

        {/* Performance Summary KPI Cards */}
        <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
          <div className="p-3.5 rounded-xl bg-slate-50 dark:bg-[#171B21] border border-slate-200 dark:border-[#394553]">
            <div className="text-[11px] text-slate-500 dark:text-[#A3ADBA]">Total Questions</div>
            <div className="font-display text-xl font-bold text-slate-900 dark:text-[#F0F3F6] mt-0.5">
              {totalCount}
            </div>
          </div>
          <div className="p-3.5 rounded-xl bg-emerald-500/10 border border-emerald-500/30">
            <div className="text-[11px] text-emerald-700 dark:text-emerald-300">Correct Answers</div>
            <div className="font-display text-xl font-bold text-emerald-700 dark:text-emerald-300 mt-0.5">
              {correctCount}
            </div>
          </div>
          <div className="p-3.5 rounded-xl bg-rose-500/10 border border-rose-500/30">
            <div className="text-[11px] text-rose-700 dark:text-rose-300">Incorrect Answers</div>
            <div className="font-display text-xl font-bold text-rose-700 dark:text-rose-300 mt-0.5">
              {incorrectCount}
            </div>
          </div>
          <div className="p-3.5 rounded-xl bg-slate-50 dark:bg-[#171B21] border border-slate-200 dark:border-[#394553]">
            <div className="text-[11px] text-slate-500 dark:text-[#A3ADBA]">
              Accuracy {unansweredCount > 0 ? `(${unansweredCount} unanswered)` : ''}
            </div>
            <div className="font-display text-xl font-bold text-slate-900 dark:text-[#F0F3F6] mt-0.5">
              {record.accuracyPercent ?? scorePercent}%
            </div>
          </div>
        </div>

        {/* Visual Distribution Bar & Topic Breakdown */}
        {totalCount > 0 && (
          <div className="space-y-4 pt-2 border-t border-slate-200 dark:border-[#394553]">
            <div className="space-y-1.5">
              <div className="flex flex-wrap items-center justify-between text-xs text-slate-600 dark:text-[#A3ADBA] gap-2">
                <span className="font-semibold text-slate-900 dark:text-[#F0F3F6] flex items-center gap-1.5">
                  <BarChart3 className="w-3.5 h-3.5 text-[#35BFA0]" /> Question Accuracy Breakdown
                </span>
                <span>
                  {correctCount} correct · {incorrectCount} incorrect
                  {unansweredCount > 0 ? ` · ${unansweredCount} unanswered` : ''}
                </span>
              </div>
              <div className="w-full h-3 rounded-full bg-slate-200 dark:bg-[#171B21] overflow-hidden flex">
                <div
                  style={{ width: `${(correctCount / totalCount) * 100}%` }}
                  className="bg-emerald-500 h-full"
                  title={`Correct: ${correctCount}`}
                />
                <div
                  style={{ width: `${(incorrectCount / totalCount) * 100}%` }}
                  className="bg-rose-500 h-full"
                  title={`Incorrect: ${incorrectCount}`}
                />
                <div
                  style={{ width: `${(unansweredCount / totalCount) * 100}%` }}
                  className="bg-[#536273] h-full"
                  title={`Unanswered: ${unansweredCount}`}
                />
              </div>
            </div>

            {topicBreakdown.length > 0 && (
              <div className="space-y-2">
                <div className="text-xs font-semibold text-slate-900 dark:text-[#F0F3F6]">
                  Topic-wise Performance
                </div>
                <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5">
                  {topicBreakdown.map((tb) => (
                    <div
                      key={tb.topic}
                      className="p-3 rounded-xl bg-slate-50 dark:bg-[#171B21] border border-slate-200 dark:border-[#394553] space-y-1.5 text-xs"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-medium text-slate-900 dark:text-[#F0F3F6] truncate">
                          {tb.topic}
                        </span>
                        <span className="font-mono text-[11px] font-semibold text-slate-700 dark:text-[#A8B5C4] shrink-0">
                          {tb.correct}/{tb.total} ({tb.accuracyPercent}%)
                        </span>
                      </div>
                      <div className="w-full h-2 rounded-full bg-slate-200 dark:bg-[#252D37] overflow-hidden">
                        <div
                          style={{ width: `${tb.accuracyPercent}%` }}
                          className={`h-full rounded-full ${
                            tb.accuracyPercent >= 70
                              ? 'bg-emerald-500'
                              : tb.accuracyPercent >= 45
                                ? 'bg-amber-500'
                                : 'bg-rose-500'
                          }`}
                        />
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>
        )}

        {/* Misconception Diagnosis & Revision Links */}
        {(record.misconceptionAnalysis || record.weakConceptIds.length > 0) && (
          <div className="rounded-xl bg-slate-50 dark:bg-[#20262E] border border-slate-200 dark:border-[#394553] p-4 space-y-3 text-xs">
            {record.misconceptionAnalysis && (
              <p className="text-slate-700 dark:text-[#F0F3F6] leading-relaxed break-words">
                <strong className="text-slate-900 dark:text-[#F0F3F6]">Diagnostic Summary:</strong>{' '}
                {record.misconceptionAnalysis}
              </p>
            )}
            {record.weakConceptIds.length > 0 && matchedSubject && (
              <div className="flex flex-wrap gap-2">
                {record.weakConceptIds.map((cid) => {
                  const c = matchedSubject.concepts.find((item) => item.id === cid);
                  if (!c) return null;
                  return (
                    <div
                      key={cid}
                      className="inline-flex items-center gap-2 px-3 py-1.5 rounded-lg bg-white dark:bg-[#171B21] border border-amber-500/35"
                    >
                      <span className="font-semibold text-slate-900 dark:text-[#F0F3F6]">{c.name}</span>
                      <button
                        type="button"
                        onClick={() => onOpenStudy(matchedSubject.id, c.id)}
                        className="inline-flex items-center gap-1 text-[#19997C] dark:text-[#35BFA0] hover:underline"
                      >
                        <BookOpen className="w-3 h-3" /> Study
                      </button>
                      <button
                        type="button"
                        onClick={() => onOpenRevision(matchedSubject.id, c.id)}
                        className="inline-flex items-center gap-1 text-amber-600 dark:text-amber-300 hover:underline"
                      >
                        <CalendarClock className="w-3 h-3" /> Plan
                      </button>
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        )}
      </section>

      {/* Question Navigator & Mode Toggle */}
      <section className="cb-steel-card rounded-2xl p-4 sm:p-5 border border-slate-200 dark:border-[#394553] space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="text-xs sm:text-sm font-semibold text-slate-900 dark:text-[#F0F3F6]">
            Question-by-Question Review ({questions.length} Questions)
          </div>

          <button
            type="button"
            data-testid="review-toggle-all-btn"
            onClick={() => setViewMode((m) => (m === 'single' ? 'all' : 'single'))}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold border border-slate-300 dark:border-[#536273] bg-white dark:bg-[#20262E] text-slate-800 dark:text-[#F0F3F6] hover:border-[#35BFA0]"
          >
            <ListChecks className="w-3.5 h-3.5 text-[#35BFA0]" />
            <span>{viewMode === 'single' ? 'Review All Questions' : 'Focus Single Question'}</span>
          </button>
        </div>

        {questions.length > 0 && (
          <div className="flex flex-wrap gap-2" role="navigation" aria-label="Question navigation">
            {questions.map((q, idx) => {
              const st = getQuestionStatus(q);
              const isActive = viewMode === 'single' && idx === safeCurrentIdx;
              const pillColor =
                st === 'correct'
                  ? 'bg-emerald-500/15 text-emerald-700 dark:text-emerald-300 border-emerald-500/40'
                  : st === 'incorrect'
                    ? 'bg-rose-500/15 text-rose-700 dark:text-rose-300 border-rose-500/40'
                    : 'bg-slate-200/80 dark:bg-[#252D37] text-slate-700 dark:text-[#A8B5C4] border-slate-300 dark:border-[#536273]';

              return (
                <button
                  key={q.id}
                  type="button"
                  data-testid={`review-q-pill-${idx + 1}`}
                  onClick={() => {
                    setCurrentIdx(idx);
                    if (viewMode === 'all') {
                      document.getElementById(`review-question-${q.id}`)?.scrollIntoView({
                        behavior: 'smooth',
                        block: 'start',
                      });
                    }
                  }}
                  className={`px-3 py-1.5 rounded-lg text-xs font-mono font-semibold border transition-all ${pillColor} ${
                    isActive ? 'ring-2 ring-[#35BFA0] ring-offset-1 dark:ring-offset-[#171B21]' : ''
                  }`}
                >
                  Q{idx + 1}
                </button>
              );
            })}
          </div>
        )}
      </section>

      {/* Readable Non-Clipping Question Cards */}
      <div className="space-y-4">
        {displayedQuestions.map((q) => {
          const qIdx = questions.findIndex((item) => item.id === q.id);
          const qNum = q.questionNumber ?? (qIdx >= 0 ? qIdx + 1 : 1);
          const st = getQuestionStatus(q);
          const selectedOptText =
            typeof q.selectedIndex === 'number' && q.options[q.selectedIndex] !== undefined
              ? q.options[q.selectedIndex]
              : null;
          const correctOptText =
            typeof q.correctIndex === 'number' && q.options[q.correctIndex] !== undefined
              ? q.options[q.correctIndex]
              : null;

          const cardBorder =
            st === 'correct'
              ? 'border-emerald-500/40'
              : st === 'incorrect'
                ? 'border-rose-500/40'
                : 'border-slate-300 dark:border-[#536273]';

          return (
            <article
              key={q.id}
              id={`review-question-${q.id}`}
              data-testid={`review-question-card-${qNum}`}
              className={`cb-steel-card rounded-2xl p-5 sm:p-6 border ${cardBorder} space-y-4 w-full min-w-0 max-w-full`}
            >
              {/* Card Header */}
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div className="flex flex-wrap items-center gap-2 min-w-0">
                  <span className="px-2.5 py-1 rounded-lg bg-slate-100 dark:bg-[#171B21] border border-slate-200 dark:border-[#394553] font-mono text-xs font-bold text-slate-900 dark:text-[#F0F3F6]">
                    Question {qNum} of {questions.length}
                  </span>
                  {q.conceptName && (
                    <span className="px-2.5 py-1 rounded-lg bg-slate-100 dark:bg-[#20262E] text-[11px] font-medium text-slate-700 dark:text-[#A8B5C4]">
                      {q.conceptName}
                    </span>
                  )}
                  {q.difficulty && (
                    <span className="px-2 py-0.5 rounded-md text-[10px] font-mono uppercase bg-slate-100 dark:bg-[#20262E] text-slate-500 dark:text-[#A3ADBA]">
                      {q.difficulty}
                    </span>
                  )}
                </div>

                <div className="flex items-center gap-2 shrink-0">
                  <span
                    className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-semibold border ${
                      st === 'correct'
                        ? 'bg-emerald-500/15 text-emerald-700 dark:text-emerald-300 border-emerald-500/35'
                        : st === 'incorrect'
                          ? 'bg-rose-500/15 text-rose-700 dark:text-rose-300 border-rose-500/35'
                          : 'bg-slate-200 dark:bg-[#252D37] text-slate-700 dark:text-[#A8B5C4] border-slate-300 dark:border-[#536273]'
                    }`}
                  >
                    {st === 'correct' ? (
                      <>
                        <CheckCircle2 className="w-3.5 h-3.5" /> Correct
                      </>
                    ) : st === 'incorrect' ? (
                      <>
                        <XCircle className="w-3.5 h-3.5" /> Incorrect
                      </>
                    ) : (
                      <>
                        <MinusCircle className="w-3.5 h-3.5" /> Unanswered
                      </>
                    )}
                  </span>
                </div>
              </div>

              {/* Full Question Prompt */}
              <h3 className="font-display text-base sm:text-lg font-semibold text-slate-950 dark:text-[#F0F3F6] leading-relaxed whitespace-pre-wrap break-words">
                {q.prompt}
              </h3>

              {/* Vertical Non-Clipping Options Stack */}
              <div className="space-y-2.5">
                {q.options.map((opt, oIdx) => {
                  const isStudentPick = q.selectedIndex === oIdx;
                  const isVerifiedCorrect = q.correctIndex === oIdx;

                  let optStyle =
                    'bg-white dark:bg-[#171B21] border-slate-200 dark:border-[#394553] text-slate-800 dark:text-[#F0F3F6]';
                  if (isVerifiedCorrect) {
                    optStyle =
                      'bg-emerald-500/10 border-emerald-500/50 text-slate-950 dark:text-[#F0F3F6]';
                  } else if (isStudentPick && st === 'incorrect') {
                    optStyle =
                      'bg-rose-500/10 border-rose-500/50 text-slate-950 dark:text-[#F0F3F6]';
                  }

                  return (
                    <div
                      key={oIdx}
                      className={`p-3.5 rounded-xl border ${optStyle} flex flex-col sm:flex-row sm:items-center justify-between gap-2 text-xs sm:text-sm min-w-0`}
                    >
                      <div className="flex items-start gap-2.5 min-w-0">
                        <span className="font-mono font-bold text-slate-500 dark:text-[#A8B5C4] shrink-0">
                          {String.fromCharCode(65 + oIdx)}.
                        </span>
                        <span className="leading-relaxed break-words">{opt}</span>
                      </div>

                      <div className="flex flex-wrap items-center gap-1.5 shrink-0">
                        {isStudentPick && (
                          <span
                            className={`px-2 py-0.5 rounded-md text-[10px] font-semibold border ${
                              st === 'correct'
                                ? 'bg-emerald-500/15 text-emerald-700 dark:text-emerald-300 border-emerald-500/35'
                                : 'bg-rose-500/15 text-rose-700 dark:text-rose-300 border-rose-500/35'
                            }`}
                          >
                            Your Answer
                          </span>
                        )}
                        {isVerifiedCorrect && (
                          <span className="px-2 py-0.5 rounded-md text-[10px] font-semibold bg-emerald-500/15 text-emerald-700 dark:text-emerald-300 border border-emerald-500/35">
                            Correct Answer
                          </span>
                        )}
                      </div>
                    </div>
                  );
                })}
              </div>

              {/* Explicit Answer Summary */}
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 rounded-xl bg-slate-50 dark:bg-[#20262E] border border-slate-200 dark:border-[#394553] p-3.5 text-xs">
                <div className="min-w-0">
                  <div className="text-slate-500 dark:text-[#A3ADBA]">Your Selected Answer</div>
                  <div className="font-semibold text-slate-900 dark:text-[#F0F3F6] mt-0.5 break-words">
                    {selectedOptText ?? 'Unanswered'}
                  </div>
                </div>
                <div className="min-w-0">
                  <div className="text-slate-500 dark:text-[#A3ADBA]">Correct Answer</div>
                  <div className="font-semibold text-emerald-700 dark:text-emerald-300 mt-0.5 break-words">
                    {correctOptText ?? 'Not stored in saved record'}
                  </div>
                </div>
              </div>

              {/* Explanation + Per-Question Read Aloud */}
              {q.explanation && (
                <div className="rounded-xl bg-white dark:bg-[#171B21] border border-slate-200 dark:border-[#394553] p-4 space-y-2 text-xs sm:text-sm">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="font-semibold text-slate-900 dark:text-[#F0F3F6]">
                      Explanation &amp; Feedback
                    </span>
                    <button
                      type="button"
                      onClick={() =>
                        handleSpeakText(
                          `Question ${qNum}. ${q.prompt}. ${q.explanation || ''}`,
                          q.id
                        )
                      }
                      className="inline-flex items-center gap-1 text-xs font-medium text-[#19997C] dark:text-[#35BFA0] hover:underline"
                    >
                      <Volume2 className="w-3.5 h-3.5" />
                      <span>
                        {speakingQuestionId === q.id && playbackState !== 'idle'
                          ? 'Replay Question Audio'
                          : `Read Aloud (${LANGUAGE_OPTIONS[language].shortTag})`}
                      </span>
                    </button>
                  </div>
                  <p className="text-slate-700 dark:text-[#A3ADBA] leading-relaxed whitespace-pre-wrap break-words">
                    {q.explanation}
                  </p>
                </div>
              )}

              {/* Source Reference / Page Numbers / Grounded Evidence */}
              {((q.sourcePages && q.sourcePages.length > 0) ||
                q.sourceReference ||
                (q.sourceEvidence && q.sourceEvidence.length > 0)) && (
                <div className="rounded-xl bg-slate-50 dark:bg-[#20262E] border border-slate-200 dark:border-[#394553] p-3.5 text-xs space-y-1.5 text-slate-600 dark:text-[#A3ADBA]">
                  <div className="font-semibold text-slate-800 dark:text-[#F0F3F6] flex items-center gap-1.5">
                    <FileText className="w-3.5 h-3.5 text-[#35BFA0]" />
                    <span>Source Material References</span>
                  </div>
                  {q.sourcePages && q.sourcePages.length > 0 && (
                    <div>
                      Source Page(s):{' '}
                      <span className="font-mono text-slate-900 dark:text-[#F0F3F6]">
                        {q.sourcePages.join(', ')}
                      </span>
                    </div>
                  )}
                  {q.sourceReference && <div className="break-words">{q.sourceReference}</div>}
                  {q.sourceEvidence &&
                    q.sourceEvidence.slice(0, 2).map((ev, eIdx) => (
                      <blockquote
                        key={eIdx}
                        className="pl-2.5 border-l-2 border-[#35BFA0]/60 italic break-words"
                      >
                        &ldquo;{ev}&rdquo;
                      </blockquote>
                    ))}
                </div>
              )}
            </article>
          );
        })}
      </div>

      {/* Previous / Next Question Footer Navigation */}
      {viewMode === 'single' && questions.length > 1 && (
        <div className="flex flex-wrap items-center justify-between gap-3 pt-2">
          <button
            type="button"
            data-testid="review-prev-question"
            disabled={safeCurrentIdx <= 0}
            onClick={() => setCurrentIdx((i) => Math.max(0, i - 1))}
            className="inline-flex items-center gap-1.5 px-4 py-2.5 rounded-xl text-xs font-semibold border border-slate-300 dark:border-[#536273] bg-white dark:bg-[#20262E] text-slate-800 dark:text-[#F0F3F6] disabled:opacity-40"
          >
            <ChevronLeft className="w-4 h-4" />
            <span>Previous Question</span>
          </button>

          <span className="text-xs font-mono text-slate-500 dark:text-[#A3ADBA]">
            {safeCurrentIdx + 1} / {questions.length}
          </span>

          <button
            type="button"
            data-testid="review-next-question"
            disabled={safeCurrentIdx >= questions.length - 1}
            onClick={() => setCurrentIdx((i) => Math.min(questions.length - 1, i + 1))}
            className="inline-flex items-center gap-1.5 px-4 py-2.5 rounded-xl text-xs font-semibold bg-slate-900 hover:bg-slate-800 dark:bg-[#35BFA0] dark:hover:bg-[#47d1b2] text-white dark:text-[#171B21] disabled:opacity-40"
          >
            <span>Next Question</span>
            <ChevronRight className="w-4 h-4" />
          </button>
        </div>
      )}
    </div>
  );
}

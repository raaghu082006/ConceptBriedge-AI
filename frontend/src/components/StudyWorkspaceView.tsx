import {
  AlertTriangle,
  ArrowLeft,
  ArrowRight,
  BookOpen,
  CheckCircle2,
  ClipboardCheck,
  FileText,
  Globe2,
  Lightbulb,
  Loader2,
  Mic,
  Pause,
  Play,
  RotateCcw,
  Sparkles,
  Volume2,
  VolumeX,
} from 'lucide-react';
import { useEffect, useMemo, useState } from 'react';
import type {
  ConceptExplainResponse,
  ConceptNode,
  Subject,
  SupportedLanguage,
} from '../types/learning';
import { explainConceptApi, updateConceptProgressApi } from '../utils/apiClient';
import {
  LANGUAGE_OPTIONS,
  pauseSpeaking,
  resumeSpeaking,
  speakTextInLanguage,
  stopSpeaking,
} from '../utils/voiceEngine';
import type { AppSection } from './TopBar';
import { VoiceTutorPanel } from './VoiceTutorPanel';

export type StudySubTab = 'explain' | 'tutor' | 'path' | 'assessments' | 'revision' | 'materials';

interface StudyWorkspaceViewProps {
  subjects: Subject[];
  activeSubjectId: string;
  initialConceptId?: string;
  language: SupportedLanguage;
  onChangeSubject: (subjectId: string) => void;
  onChangeLanguage: (lang: SupportedLanguage) => void;
  onUpdateSubject: (updated: Subject) => void;
  onPracticeConcept: (subjectId: string, conceptId: string) => void;
  onNavigate: (section: AppSection) => void;
}

const STYLE_OPTIONS = [
  { id: 'Simple Explanation', label: 'Simple' },
  { id: 'Explain Like I\'m a Beginner', label: 'Beginner' },
  { id: 'Step-by-Step Explanation', label: 'Step-by-Step' },
  { id: 'Real-World Example', label: 'Real-World Example' },
];

export function StudyWorkspaceView({
  subjects,
  activeSubjectId,
  initialConceptId,
  language,
  onChangeSubject,
  onChangeLanguage,
  onUpdateSubject,
  onPracticeConcept,
  onNavigate,
}: StudyWorkspaceViewProps) {
  const activeSubject = subjects.find((s) => s.id === activeSubjectId) ?? subjects[0];
  const [selectedConceptId, setSelectedConceptId] = useState<string>(initialConceptId ?? '');
  const [showVoiceDrawer, setShowVoiceDrawer] = useState<boolean>(false);
  const [styleChoice, setStyleChoice] = useState<string>('Simple Explanation');
  const [adaptiveExplain, setAdaptiveExplain] = useState<ConceptExplainResponse | null>(null);
  const [isLoadingExplain, setIsLoadingExplain] = useState(false);
  const [explainError, setExplainError] = useState('');
  const [isUpdatingMastery, setIsUpdatingMastery] = useState(false);
  const [voiceSpeakError, setVoiceSpeakError] = useState('');
  const [playbackState, setPlaybackState] = useState<'idle' | 'speaking' | 'paused'>('idle');
  const [voiceMetaLabel, setVoiceMetaLabel] = useState('');

  useEffect(() => {
    if (initialConceptId) setSelectedConceptId(initialConceptId);
  }, [initialConceptId]);

  useEffect(() => {
    if (!activeSubject || activeSubject.concepts.length === 0) {
      setSelectedConceptId('');
      return;
    }
    const valid = activeSubject.concepts.some((c) => c.id === selectedConceptId);
    if (!valid) setSelectedConceptId(activeSubject.concepts[0].id);
  }, [activeSubject, selectedConceptId]);

  useEffect(() => {
    setAdaptiveExplain(null);
    setExplainError('');
    setVoiceSpeakError('');
    setPlaybackState('idle');
    setVoiceMetaLabel('');
    stopSpeaking();
    return () => stopSpeaking();
  }, [selectedConceptId, activeSubject?.id, language]);

  const currentIdx = useMemo(() => {
    if (!activeSubject) return -1;
    return activeSubject.concepts.findIndex((c) => c.id === selectedConceptId);
  }, [activeSubject, selectedConceptId]);

  const activeConcept: ConceptNode | undefined =
    currentIdx >= 0 && activeSubject ? activeSubject.concepts[currentIdx] : undefined;

  if (!activeSubject) {
    return (
      <div className="cb-steel-card rounded-2xl p-10 text-center space-y-3">
        <p className="text-sm font-medium text-slate-800 dark:text-[#F0F3F6]">
          No subjects available yet.
        </p>
        <button
          type="button"
          onClick={() => onNavigate('upload')}
          className="px-4 py-2 rounded-xl text-xs font-semibold bg-slate-900 dark:bg-[#536273] text-white"
        >
          Upload Study Material
        </button>
      </div>
    );
  }

  const chapterById = new Map(activeSubject.chapters.map((ch) => [ch.id, ch]));
  const conceptChapter = activeConcept?.chapterId ? chapterById.get(activeConcept.chapterId) : undefined;
  const linkedMaterial = conceptChapter?.materialId
    ? activeSubject.materials.find((m) => m.id === conceptChapter.materialId)
    : activeSubject.materials[0];

  const prevConcept = currentIdx > 0 ? activeSubject.concepts[currentIdx - 1] : null;
  const nextConcept =
    currentIdx >= 0 && currentIdx < activeSubject.concepts.length - 1
      ? activeSubject.concepts[currentIdx + 1]
      : null;

  async function handleGenerateLanguageExplanation() {
    if (!activeConcept || isLoadingExplain) return;
    setExplainError('');
    setIsLoadingExplain(true);
    try {
      const res = await explainConceptApi(activeConcept.id, {
        style: styleChoice,
        language,
      });
      setAdaptiveExplain(res);
    } catch (err) {
      setExplainError(
        err instanceof Error
          ? err.message
          : `Failed to generate ${LANGUAGE_OPTIONS[language].label} explanation. Please retry.`
      );
    } finally {
      setIsLoadingExplain(false);
    }
  }

  async function handleMarkStudied() {
    if (!activeConcept || isUpdatingMastery) return;
    setIsUpdatingMastery(true);
    try {
      const nextMastery = Math.min(100, Math.max(activeConcept.mastery + 12, 65));
      const nextStatus: ConceptNode['status'] = nextMastery >= 75 ? 'mastered' : 'in_progress';
      const updated = await updateConceptProgressApi(activeSubject.id, activeConcept.id, {
        mastery: nextMastery,
        status: nextStatus,
        lastReviewedAt: new Date().toISOString(),
        action: 'studied',
        note: `Studied in Workspace (${LANGUAGE_OPTIONS[language].label})`,
      });
      onUpdateSubject(updated);
    } finally {
      setIsUpdatingMastery(false);
    }
  }

  function handleSpeakConcept() {
    if (!activeConcept) return;
    setVoiceSpeakError('');
    const spokenText = adaptiveExplain
      ? `${activeConcept.name}. ${adaptiveExplain.summary}. ${adaptiveExplain.explanation}`
      : `${activeConcept.name}. ${activeConcept.summary}`;
    speakTextInLanguage(spokenText, language, {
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
        setVoiceSpeakError(msg);
      },
    });
  }

  function handleStopSpeakConcept() {
    stopSpeaking();
    setPlaybackState('idle');
    setVoiceMetaLabel('');
  }

  const displayedExplanation = adaptiveExplain?.explanation || activeConcept?.summary || '';
  const displayedKeyPoints =
    adaptiveExplain?.step_by_step_points && adaptiveExplain.step_by_step_points.length > 0
      ? adaptiveExplain.step_by_step_points
      : activeConcept?.keyPoints ?? [];
  const displayedExamples = adaptiveExplain?.example_or_analogy
    ? [adaptiveExplain.example_or_analogy]
    : activeConcept?.examples ?? [];
  const displayedTakeaways = adaptiveExplain?.key_takeaways ?? [];
  const displayedEvidence =
    adaptiveExplain?.grounded_evidence && adaptiveExplain.grounded_evidence.length > 0
      ? adaptiveExplain.grounded_evidence
      : activeConcept?.sourceEvidence ?? [];
  const displayedPages =
    adaptiveExplain?.source_pages && adaptiveExplain.source_pages.length > 0
      ? adaptiveExplain.source_pages
      : activeConcept?.sourcePages && activeConcept.sourcePages.length > 0
        ? activeConcept.sourcePages
        : [1];

  return (
    <div className="space-y-6">
      {/* Top Workspace Toolbar */}
      <div className="cb-steel-card rounded-2xl p-4 sm:p-5 flex flex-col lg:flex-row lg:items-center justify-between gap-4">
        <div className="flex flex-wrap items-center gap-3">
          <div>
            <label htmlFor="study-subject-select" className="block text-[10px] font-semibold uppercase tracking-wider text-slate-500 dark:text-[#A3ADBA] mb-1">
              Subject
            </label>
            <select
              id="study-subject-select"
              value={activeSubject.id}
              onChange={(e) => onChangeSubject(e.target.value)}
              className="px-3 py-1.5 text-xs sm:text-sm rounded-lg bg-white dark:bg-[#171B21] border border-slate-300 dark:border-[#394553] text-slate-900 dark:text-[#F0F3F6]"
            >
              {subjects.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.name}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label htmlFor="study-concept-select" className="block text-[10px] font-semibold uppercase tracking-wider text-slate-500 dark:text-[#A3ADBA] mb-1">
              Concept
            </label>
            <select
              id="study-concept-select"
              value={selectedConceptId}
              onChange={(e) => setSelectedConceptId(e.target.value)}
              className="px-3 py-1.5 text-xs sm:text-sm rounded-lg bg-white dark:bg-[#171B21] border border-slate-300 dark:border-[#394553] text-slate-900 dark:text-[#F0F3F6] min-w-[180px]"
            >
              {activeSubject.concepts.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name} ({c.mastery}%)
                </option>
              ))}
            </select>
          </div>

          <div>
            <label htmlFor="study-lang-select" className="block text-[10px] font-semibold uppercase tracking-wider text-slate-500 dark:text-[#A3ADBA] mb-1">
              Language
            </label>
            <div className="relative">
              <Globe2 className="w-3.5 h-3.5 text-slate-400 absolute left-2.5 top-1/2 -translate-y-1/2 pointer-events-none" />
              <select
                id="study-lang-select"
                value={language}
                onChange={(e) => onChangeLanguage(e.target.value as SupportedLanguage)}
                className="pl-8 pr-3 py-1.5 text-xs sm:text-sm rounded-lg bg-white dark:bg-[#171B21] border border-slate-300 dark:border-[#394553] text-slate-900 dark:text-[#F0F3F6]"
              >
                <option value="english">English</option>
                <option value="hindi">हिन्दी (Hindi)</option>
                <option value="kannada">ಕನ್ನಡ (Kannada)</option>
              </select>
            </div>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            disabled={!prevConcept}
            onClick={() => prevConcept && setSelectedConceptId(prevConcept.id)}
            className="inline-flex items-center gap-1 px-3 py-2 rounded-lg text-xs font-medium bg-white dark:bg-[#20262E] border border-slate-300 dark:border-[#394553] text-slate-700 dark:text-[#F0F3F6] disabled:opacity-40"
          >
            <ArrowLeft className="w-3.5 h-3.5" />
            <span>Prev Concept</span>
          </button>
          <button
            type="button"
            disabled={!nextConcept}
            onClick={() => nextConcept && setSelectedConceptId(nextConcept.id)}
            className="inline-flex items-center gap-1 px-3 py-2 rounded-lg text-xs font-medium bg-white dark:bg-[#20262E] border border-slate-300 dark:border-[#394553] text-slate-700 dark:text-[#F0F3F6] disabled:opacity-40"
          >
            <span>Next Concept</span>
            <ArrowRight className="w-3.5 h-3.5" />
          </button>
          <button
            type="button"
            onClick={() => setShowVoiceDrawer((v) => !v)}
            className={`inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg text-xs font-semibold ${
              showVoiceDrawer
                ? 'bg-slate-900 text-white dark:bg-[#A8B5C4] dark:text-[#171B21]'
                : 'bg-slate-900 dark:bg-[#536273] text-white'
            }`}
          >
            <Mic className="w-3.5 h-3.5" />
            <span>{showVoiceDrawer ? 'Hide AI & Voice Tutor' : 'Open AI & Voice Tutor'}</span>
          </button>
        </div>
      </div>

      {/* Focused Reading + Optional Tutor Layout */}
      <div className={`grid grid-cols-1 ${showVoiceDrawer ? 'xl:grid-cols-12' : ''} gap-6 items-start`}>
        {/* Clean Reading Panel */}
        <article className={`${showVoiceDrawer ? 'xl:col-span-7' : ''} cb-steel-card rounded-2xl p-6 sm:p-8 space-y-6`}>
          {!activeConcept ? (
            <div className="py-10 text-center text-sm text-slate-600 dark:text-[#A3ADBA]">
              This subject has no concepts yet. Upload materials to extract concepts first.
            </div>
          ) : (
            <>
              {/* Concept Title & Mastery Bar */}
              <div className="space-y-3 border-b border-slate-200 dark:border-[#394553] pb-5">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div className="flex items-center gap-2 text-xs text-slate-500 dark:text-[#A8B5C4]">
                    <BookOpen className="w-3.5 h-3.5" />
                    <span>{activeSubject.name}</span>
                    <span>·</span>
                    <span>{conceptChapter?.title || activeConcept.topic}</span>
                    <span>·</span>
                    <span className="capitalize">{activeConcept.difficulty}</span>
                  </div>

                  <div className="flex flex-wrap items-center gap-2">
                    <button
                      type="button"
                      onClick={handleSpeakConcept}
                      data-testid="study-read-aloud-btn"
                      className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-xs font-medium bg-slate-100 dark:bg-[#20262E] border border-slate-300 dark:border-[#394553] text-slate-700 dark:text-[#A8B5C4] hover:border-[#35BFA0]"
                    >
                      {playbackState === 'idle' ? <Volume2 className="w-3.5 h-3.5" /> : <RotateCcw className="w-3.5 h-3.5" />}
                      <span>{playbackState === 'idle' ? `Read Aloud (${LANGUAGE_OPTIONS[language].shortTag})` : 'Replay'}</span>
                    </button>
                    {playbackState === 'speaking' && (
                      <button
                        type="button"
                        onClick={() => {
                          if (pauseSpeaking()) setPlaybackState('paused');
                        }}
                        className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-xs font-medium bg-[#35BFA0]/15 text-[#19997C] dark:text-[#35BFA0] border border-[#35BFA0]/35"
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
                        className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-xs font-medium bg-[#35BFA0]/15 text-[#19997C] dark:text-[#35BFA0] border border-[#35BFA0]/35"
                      >
                        <Play className="w-3.5 h-3.5" /> Resume
                      </button>
                    )}
                    {playbackState !== 'idle' && (
                      <button
                        type="button"
                        onClick={handleStopSpeakConcept}
                        className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-xs font-medium bg-rose-500/10 text-rose-600 dark:text-rose-400 border border-rose-500/35"
                      >
                        <VolumeX className="w-3.5 h-3.5" /> Stop
                      </button>
                    )}
                    <button
                      type="button"
                      disabled={isUpdatingMastery}
                      onClick={handleMarkStudied}
                      className="inline-flex items-center gap-1 px-3 py-1 rounded-lg text-xs font-semibold bg-emerald-600 hover:bg-emerald-500 text-white"
                    >
                      <CheckCircle2 className="w-3.5 h-3.5" />
                      <span>Mark Studied</span>
                    </button>
                  </div>
                </div>
                {voiceMetaLabel && (
                  <div className="text-[11px] font-mono text-[#19997C] dark:text-[#35BFA0]">
                    Audio voice active: {voiceMetaLabel}
                  </div>
                )}

                <h1 className="font-display text-2xl sm:text-3xl font-bold text-slate-900 dark:text-[#F0F3F6]">
                  {activeConcept.name}
                </h1>

                <div className="flex items-center gap-3 pt-1">
                  <div className="flex-1 h-2 rounded-full bg-slate-200 dark:bg-[#171B21] overflow-hidden">
                    <div
                      className="h-full rounded-full bg-emerald-500 transition-all"
                      style={{ width: `${activeConcept.mastery}%` }}
                    />
                  </div>
                  <span className="text-xs font-mono font-semibold text-slate-700 dark:text-[#A8B5C4]">
                    {activeConcept.mastery}% mastery
                  </span>
                </div>
              </div>

              {voiceSpeakError && (
                <div className="p-3 rounded-lg bg-amber-500/10 border border-amber-500/30 text-xs text-amber-800 dark:text-amber-200 flex items-center gap-2">
                  <AlertTriangle className="w-4 h-4 shrink-0" />
                  <span>{voiceSpeakError}</span>
                </div>
              )}

              {/* Adaptive Language Explanation Trigger */}
              <div className="rounded-xl bg-slate-50 dark:bg-[#20262E] border border-slate-200 dark:border-[#394553] p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                <div className="text-xs text-slate-600 dark:text-[#A3ADBA]">
                  Generate tailored explanation in <strong className="text-slate-900 dark:text-[#F0F3F6]">{LANGUAGE_OPTIONS[language].nativeLabel}</strong>:
                </div>
                <div className="flex flex-wrap items-center gap-2">
                  <select
                    aria-label="Explanation style"
                    value={styleChoice}
                    onChange={(e) => setStyleChoice(e.target.value)}
                    className="px-2.5 py-1.5 text-xs rounded-lg bg-white dark:bg-[#171B21] border border-slate-300 dark:border-[#394553] text-slate-900 dark:text-[#F0F3F6]"
                  >
                    {STYLE_OPTIONS.map((st) => (
                      <option key={st.id} value={st.id}>
                        {st.label}
                      </option>
                    ))}
                  </select>
                  <button
                    type="button"
                    disabled={isLoadingExplain}
                    onClick={handleGenerateLanguageExplanation}
                    className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold bg-slate-900 dark:bg-[#536273] text-white disabled:opacity-50"
                  >
                    {isLoadingExplain ? (
                      <Loader2 className="w-3.5 h-3.5 animate-spin" />
                    ) : (
                      <Sparkles className="w-3.5 h-3.5" />
                    )}
                    <span>Explain in {LANGUAGE_OPTIONS[language].label}</span>
                  </button>
                </div>
              </div>

              {explainError && (
                <div role="alert" className="p-3 rounded-xl bg-rose-500/10 border border-rose-500/30 text-xs text-rose-700 dark:text-rose-200 flex items-center justify-between gap-2">
                  <span>{explainError}</span>
                  <button
                    type="button"
                    onClick={handleGenerateLanguageExplanation}
                    className="px-2.5 py-1 rounded bg-rose-600 text-white text-[11px] font-semibold"
                  >
                    Retry
                  </button>
                </div>
              )}

              {/* Definition */}
              <section className="space-y-2">
                <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-500 dark:text-[#A8B5C4]">
                  Definition &amp; Explanation
                </h2>
                {adaptiveExplain?.summary && (
                  <p className="text-sm font-medium text-slate-900 dark:text-[#F0F3F6] leading-relaxed">
                    {adaptiveExplain.summary}
                  </p>
                )}
                <p className="text-sm sm:text-[15px] text-slate-700 dark:text-[#F0F3F6]/90 leading-relaxed whitespace-pre-wrap">
                  {displayedExplanation}
                </p>
              </section>

              {/* Key Points */}
              {displayedKeyPoints.length > 0 && (
                <section className="space-y-2">
                  <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-500 dark:text-[#A8B5C4]">
                    Key Points
                  </h2>
                  <ul className="space-y-2">
                    {displayedKeyPoints.map((pt, idx) => (
                      <li
                        key={idx}
                        className="flex items-start gap-2.5 p-3 rounded-xl bg-slate-50 dark:bg-[#20262E] border border-slate-200 dark:border-[#394553] text-xs sm:text-sm text-slate-800 dark:text-[#F0F3F6]"
                      >
                        <span className="font-mono text-xs text-slate-400 dark:text-[#A8B5C4]">0{idx + 1}</span>
                        <span>{pt}</span>
                      </li>
                    ))}
                  </ul>
                </section>
              )}

              {/* Examples */}
              {displayedExamples.length > 0 && (
                <section className="space-y-2">
                  <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-500 dark:text-[#A8B5C4] flex items-center gap-1.5">
                    <Lightbulb className="w-3.5 h-3.5" />
                    <span>Examples &amp; Analogies</span>
                  </h2>
                  <div className="space-y-2">
                    {displayedExamples.map((ex, idx) => (
                      <div
                        key={idx}
                        className="p-3.5 rounded-xl bg-slate-50 dark:bg-[#20262E] border border-slate-200 dark:border-[#394553] text-xs sm:text-sm text-slate-700 dark:text-[#F0F3F6]"
                      >
                        {ex}
                      </div>
                    ))}
                  </div>
                </section>
              )}

              {displayedTakeaways.length > 0 && (
                <section className="space-y-1.5">
                  <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-500 dark:text-[#A8B5C4]">
                    Key Takeaways
                  </h2>
                  <ul className="list-disc pl-5 text-xs sm:text-sm text-slate-700 dark:text-[#A3ADBA] space-y-1">
                    {displayedTakeaways.map((t, i) => (
                      <li key={i}>{t}</li>
                    ))}
                  </ul>
                </section>
              )}

              {/* Source Material Evidence & Page/Slide Citation */}
              <section className="rounded-xl bg-slate-50 dark:bg-[#20262E] border border-slate-200 dark:border-[#394553] p-4 space-y-2">
                <div className="flex items-center justify-between text-xs font-semibold text-slate-800 dark:text-[#F0F3F6]">
                  <span className="inline-flex items-center gap-1.5">
                    <FileText className="w-3.5 h-3.5 text-[#A8B5C4]" />
                    <span>Source Material &amp; Grounded Evidence</span>
                  </span>
                  <span className="font-mono text-[11px] text-slate-500 dark:text-[#A8B5C4]">
                    {linkedMaterial?.fileName || 'Uploaded Study Material'} ·{' '}
                    {linkedMaterial?.sourceFormat === 'pptx' || linkedMaterial?.sourceFormat === 'ppt' ? 'Slide' : 'Page'}{' '}
                    {displayedPages.join(', ')}
                  </span>
                </div>
                {displayedEvidence.length > 0 ? (
                  <div className="space-y-1.5">
                    {displayedEvidence.slice(0, 3).map((ev, idx) => (
                      <blockquote
                        key={idx}
                        className="text-xs italic text-slate-600 dark:text-[#A3ADBA] border-l-2 border-slate-400 dark:border-[#536273] pl-3"
                      >
                        &ldquo;{ev}&rdquo;
                      </blockquote>
                    ))}
                  </div>
                ) : (
                  <p className="text-xs text-slate-500 dark:text-[#A3ADBA]">
                    Grounded in page {displayedPages.join(', ')} of your subject notes.
                  </p>
                )}
              </section>

              {/* Related Concepts + Quick Practice Button */}
              <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 pt-2 border-t border-slate-200 dark:border-[#394553]">
                <div className="flex flex-wrap items-center gap-1.5">
                  <span className="text-xs font-medium text-slate-500 dark:text-[#A3ADBA]">Related:</span>
                  {activeConcept.relatedConcepts.length === 0 ? (
                    <span className="text-xs text-slate-400 dark:text-[#7D8B99]">None linked</span>
                  ) : (
                    activeConcept.relatedConcepts.map((rid) => {
                      const rel = activeSubject.concepts.find((c) => c.id === rid);
                      if (!rel) return null;
                      return (
                        <button
                          key={rid}
                          type="button"
                          onClick={() => setSelectedConceptId(rid)}
                          className="px-2.5 py-1 rounded-lg text-xs bg-slate-100 dark:bg-[#20262E] border border-slate-200 dark:border-[#394553] text-slate-800 dark:text-[#F0F3F6]"
                        >
                          {rel.name}
                        </button>
                      );
                    })
                  )}
                </div>

                <button
                  type="button"
                  onClick={() => onPracticeConcept(activeSubject.id, activeConcept.id)}
                  className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl text-xs font-semibold bg-slate-900 dark:bg-[#536273] text-white shrink-0"
                >
                  <ClipboardCheck className="w-3.5 h-3.5" />
                  <span>Practice This Concept</span>
                </button>
              </div>
            </>
          )}
        </article>

        {/* Side Voice & Text Tutor */}
        {showVoiceDrawer && (
          <div className="xl:col-span-5">
            <VoiceTutorPanel
              subjects={subjects}
              activeSubjectId={activeSubject.id}
              activeConceptId={activeConcept?.id}
              language={language}
              onChangeSubject={onChangeSubject}
              onChangeLanguage={onChangeLanguage}
              onUpdateSubject={onUpdateSubject}
            />
          </div>
        )}
      </div>
    </div>
  );
}

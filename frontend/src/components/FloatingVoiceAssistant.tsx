import { Mic, X } from 'lucide-react';
import { useState } from 'react';
import type { Subject, SupportedLanguage } from '../types/learning';
import { LANGUAGE_OPTIONS } from '../utils/voiceEngine';
import { VoiceTutorPanel } from './VoiceTutorPanel';

interface FloatingVoiceAssistantProps {
  subjects: Subject[];
  activeSubjectId: string;
  activeConceptId?: string;
  language: SupportedLanguage;
  onChangeSubject: (subjectId: string) => void;
  onChangeLanguage: (lang: SupportedLanguage) => void;
  onUpdateSubject: (updated: Subject) => void;
}

export function FloatingVoiceAssistant({
  subjects,
  activeSubjectId,
  activeConceptId,
  language,
  onChangeSubject,
  onChangeLanguage,
  onUpdateSubject,
}: FloatingVoiceAssistantProps) {
  const [open, setOpen] = useState(false);

  return (
    <div className="fixed bottom-5 right-5 z-40">
      {open ? (
        <div
          data-testid="floating-voice-drawer"
          className="w-[360px] sm:w-[430px] max-w-[92vw] shadow-2xl rounded-2xl overflow-hidden border border-slate-300 dark:border-[#536273]"
        >
          <div className="flex items-center justify-between px-4 py-2.5 bg-slate-900 dark:bg-[#20262E] text-white border-b border-slate-700 dark:border-[#394553]">
            <span className="text-xs font-semibold flex items-center gap-2">
              <Mic className="w-3.5 h-3.5 text-[#A8B5C4]" />
              Quick Voice Tutor ({LANGUAGE_OPTIONS[language].label})
            </span>
            <button
              type="button"
              onClick={() => setOpen(false)}
              aria-label="Close voice assistant"
              className="p-1 rounded hover:bg-white/10 text-slate-300 hover:text-white"
            >
              <X className="w-4 h-4" />
            </button>
          </div>
          <VoiceTutorPanel
            subjects={subjects}
            activeSubjectId={activeSubjectId}
            activeConceptId={activeConceptId}
            language={language}
            compact
            onChangeSubject={onChangeSubject}
            onChangeLanguage={onChangeLanguage}
            onUpdateSubject={onUpdateSubject}
          />
        </div>
      ) : (
        <button
          type="button"
          onClick={() => setOpen(true)}
          data-testid="floating-voice-button"
          aria-label="Open AI Voice Assistant"
          className="group flex items-center gap-2.5 px-4 py-3 rounded-full bg-slate-900 hover:bg-slate-800 dark:bg-[#252D37] dark:hover:bg-[#313B47] text-white dark:text-[#F0F3F6] border border-slate-700 dark:border-[#536273] shadow-xl transition-all"
        >
          <span className="w-7 h-7 rounded-full bg-[#536273]/40 flex items-center justify-center">
            <Mic className="w-4 h-4 text-[#A8B5C4]" />
          </span>
          <span className="text-xs font-semibold pr-1 hidden sm:inline">
            Voice Tutor · {LANGUAGE_OPTIONS[language].shortTag}
          </span>
        </button>
      )}
    </div>
  );
}

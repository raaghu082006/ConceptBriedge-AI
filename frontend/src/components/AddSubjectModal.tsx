import { Search, X } from 'lucide-react';
import { motion } from 'motion/react';
import { useState } from 'react';
import { ACADEMIC_STREAM_CATALOG } from '../data/subjectCatalog';

interface AddSubjectModalProps {
  isOpen: boolean;
  existingSubjectNames: string[];
  reducedMotion?: boolean;
  onClose: () => void;
  onCreateSubject: (params: {
    name: string;
    category: string;
    level: string;
    description: string;
  }) => void;
}

export function AddSubjectModal({
  isOpen,
  existingSubjectNames,
  reducedMotion = false,
  onClose,
  onCreateSubject,
}: AddSubjectModalProps) {
  const [tab, setTab] = useState<'custom' | 'catalog'>('custom');
  const [name, setName] = useState('');
  const [category, setCategory] = useState('Science');
  const [customCategory, setCustomCategory] = useState('');
  const [level, setLevel] = useState('Undergraduate');
  const [description, setDescription] = useState('');
  const [error, setError] = useState('');
  const [catalogSearch, setCatalogSearch] = useState('');

  if (!isOpen) return null;

  const existingLower = new Set(existingSubjectNames.map((n) => n.trim().toLowerCase()));

  function handleCustomSubmit(e: React.FormEvent) {
    e.preventDefault();
    const trimmedName = name.trim();
    const chosenCategory =
      category === '__custom__' ? customCategory.trim() : category.trim();

    if (!trimmedName) {
      setError('Please enter a subject name.');
      return;
    }
    if (!chosenCategory) {
      setError('Please enter a category name.');
      return;
    }
    if (existingLower.has(trimmedName.toLowerCase())) {
      setError(`"${trimmedName}" is already in your subjects.`);
      return;
    }

    onCreateSubject({
      name: trimmedName,
      category: chosenCategory,
      level,
      description,
    });
    setName('');
    setDescription('');
    setCustomCategory('');
    setError('');
    onClose();
  }

  function handlePickSuggestion(subjectName: string, streamCategory: string) {
    if (existingLower.has(subjectName.toLowerCase())) return;
    onCreateSubject({
      name: subjectName,
      category: streamCategory,
      level: streamCategory === 'School Education' ? 'High School' : 'Undergraduate',
      description: `Personalized workspace and adaptive study path for ${subjectName}.`,
    });
    onClose();
  }

  const query = catalogSearch.trim().toLowerCase();

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/65 p-4"
      role="dialog"
      aria-modal="true"
      aria-labelledby="add-subject-dialog-title"
    >
      <motion.div
        initial={reducedMotion ? false : { opacity: 0, scale: 0.96, y: 8 }}
        animate={{ opacity: 1, scale: 1, y: 0 }}
        transition={{ duration: 0.2 }}
        className="cb-glass-panel border border-slate-200 dark:border-[#394553] rounded-2xl w-full max-w-2xl max-h-[88vh] flex flex-col overflow-hidden shadow-2xl"
      >
        <div className="flex items-center justify-between px-6 py-4 border-b border-slate-200 dark:border-[#394553]">
          <div>
            <h2
              id="add-subject-dialog-title"
              className="font-display text-lg font-semibold text-slate-900 dark:text-[#F0F3F6]"
            >
              Add a Learning Subject
            </h2>
            <p className="text-xs text-slate-500 dark:text-[#A3ADBA] mt-0.5">
              Create any custom subject or pick from academic stream suggestions.
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close Add Subject modal"
            className="p-2 text-slate-500 dark:text-[#A3ADBA] hover:text-slate-900 dark:hover:text-[#F0F3F6] rounded-lg hover:bg-slate-100 dark:hover:bg-[#252D37]"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        {/* Mode switch */}
        <div className="px-6 pt-4">
          <div className="inline-flex p-1 bg-slate-100 dark:bg-[#171B21] rounded-lg border border-transparent dark:border-[#394553]" role="tablist">
            <button
              type="button"
              role="tab"
              aria-selected={tab === 'custom'}
              onClick={() => {
                setTab('custom');
                setError('');
              }}
              className={`px-3.5 py-1.5 text-sm font-medium rounded-md transition-colors whitespace-nowrap ${
                tab === 'custom'
                  ? 'bg-white dark:bg-[#536273] text-slate-900 dark:text-[#F0F3F6] shadow-xs'
                  : 'text-slate-600 dark:text-[#A3ADBA] hover:text-slate-900 dark:hover:text-[#F0F3F6]'
              }`}
            >
              Custom Subject
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={tab === 'catalog'}
              onClick={() => {
                setTab('catalog');
                setError('');
              }}
              className={`px-3.5 py-1.5 text-sm font-medium rounded-md transition-colors whitespace-nowrap ${
                tab === 'catalog'
                  ? 'bg-white dark:bg-[#536273] text-slate-900 dark:text-[#F0F3F6] shadow-xs'
                  : 'text-slate-600 dark:text-[#A3ADBA] hover:text-slate-900 dark:hover:text-[#F0F3F6]'
              }`}
            >
              Browse Suggested Streams
            </button>
          </div>
        </div>

        {tab === 'custom' ? (
          <form onSubmit={handleCustomSubmit} className="p-6 space-y-4 overflow-y-auto">
            {error && (
              <div
                role="alert"
                className="px-3.5 py-2.5 text-sm text-rose-700 dark:text-rose-200 bg-rose-50 dark:bg-rose-950/60 border border-rose-200 dark:border-rose-500/40 rounded-lg"
              >
                {error}
              </div>
            )}

            <div>
              <label
                htmlFor="custom-subject-name"
                className="block text-sm font-medium text-slate-800 dark:text-slate-200 mb-1.5"
              >
                Subject Name
              </label>
              <input
                id="custom-subject-name"
                type="text"
                value={name}
                onChange={(e) => {
                  setName(e.target.value);
                  if (error) setError('');
                }}
                placeholder="e.g., Organic Chemistry, Constitutional Law, Japanese, Linear Algebra"
                className="w-full px-3.5 py-2 text-sm bg-white dark:bg-[#171B21] border border-slate-300 dark:border-[#394553] text-slate-900 dark:text-[#F0F3F6] rounded-lg focus:outline-none focus:ring-2 focus:ring-[#536273]"
              />
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <div>
                <label
                  htmlFor="custom-subject-category"
                  className="block text-sm font-medium text-slate-800 dark:text-slate-200 mb-1.5"
                >
                  Academic Stream / Category
                </label>
                <select
                  id="custom-subject-category"
                  value={category}
                  onChange={(e) => setCategory(e.target.value)}
                  className="w-full px-3.5 py-2 text-sm bg-white dark:bg-[#171B21] border border-slate-300 dark:border-[#394553] text-slate-900 dark:text-[#F0F3F6] rounded-lg focus:outline-none focus:ring-2 focus:ring-[#536273]"
                >
                  {ACADEMIC_STREAM_CATALOG.map((g) => (
                    <option key={g.category} value={g.category}>
                      {g.category}
                    </option>
                  ))}
                  <option value="__custom__">Create Custom Category...</option>
                </select>
              </div>

              <div>
                <label
                  htmlFor="custom-subject-level"
                  className="block text-sm font-medium text-slate-800 dark:text-slate-200 mb-1.5"
                >
                  Educational Level
                </label>
                <select
                  id="custom-subject-level"
                  value={level}
                  onChange={(e) => setLevel(e.target.value)}
                  className="w-full px-3.5 py-2 text-sm bg-white dark:bg-[#171B21] border border-slate-300 dark:border-[#394553] text-slate-900 dark:text-[#F0F3F6] rounded-lg focus:outline-none focus:ring-2 focus:ring-[#536273]"
                >
                  <option value="School / K-12">School / K-12</option>
                  <option value="High School / AP">High School / AP</option>
                  <option value="Undergraduate">Undergraduate</option>
                  <option value="Graduate / Research">Graduate / Research</option>
                  <option value="Competitive Exam">Competitive Exam</option>
                  <option value="Professional Certification">Professional Certification</option>
                  <option value="Independent Learning">Independent Learning</option>
                </select>
              </div>
            </div>

            {category === '__custom__' && (
              <div>
                <label
                  htmlFor="custom-category-input"
                  className="block text-sm font-medium text-slate-800 dark:text-slate-200 mb-1.5"
                >
                  Custom Category Name
                </label>
                <input
                  id="custom-category-input"
                  type="text"
                  value={customCategory}
                  onChange={(e) => setCustomCategory(e.target.value)}
                  placeholder="e.g., Medical Sciences, Music Conservatory, Architecture"
                  className="w-full px-3.5 py-2 text-sm bg-white dark:bg-[#171B21] border border-slate-300 dark:border-[#394553] text-slate-900 dark:text-[#F0F3F6] rounded-lg focus:outline-none focus:ring-2 focus:ring-[#536273]"
                />
              </div>
            )}

            <div>
              <label
                htmlFor="custom-subject-desc"
                className="block text-sm font-medium text-slate-800 dark:text-slate-200 mb-1.5"
              >
                Learning Goal or Description (optional)
              </label>
              <textarea
                id="custom-subject-desc"
                rows={2}
                value={description}
                onChange={(e) => setDescription(e.target.value)}
                placeholder="Topics you want to master, exam focus, or syllabus overview..."
                className="w-full px-3.5 py-2 text-sm bg-white dark:bg-[#171B21] border border-slate-300 dark:border-[#394553] text-slate-900 dark:text-[#F0F3F6] rounded-lg focus:outline-none focus:ring-2 focus:ring-[#536273]"
              />
            </div>

            <div className="pt-2 flex items-center justify-end gap-3">
              <button
                type="button"
                onClick={onClose}
                className="px-4 py-2 text-sm font-medium text-slate-700 dark:text-[#A8B5C4] bg-white dark:bg-[#20262E] border border-slate-300 dark:border-[#394553] rounded-lg hover:bg-slate-50 dark:hover:bg-[#252D37]"
              >
                Cancel
              </button>
              <button
                type="submit"
                className="px-4 py-2 text-sm font-semibold text-white dark:text-[#171B21] bg-slate-900 hover:bg-slate-800 dark:bg-[#A8B5C4] dark:hover:bg-[#F0F3F6] rounded-lg"
              >
                Create Subject
              </button>
            </div>
          </form>
        ) : (
          <div className="p-6 flex flex-col gap-4 overflow-y-auto">
            <div className="relative">
              <Search
                className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2"
                aria-hidden="true"
              />
              <label htmlFor="modal-catalog-search" className="sr-only">
                Filter suggested subjects
              </label>
              <input
                id="modal-catalog-search"
                type="text"
                value={catalogSearch}
                onChange={(e) => setCatalogSearch(e.target.value)}
                placeholder="Search across Engineering, Science, Commerce, Humanities, School, Exams..."
                className="w-full pl-9 pr-3.5 py-2 text-sm bg-white dark:bg-[#171B21] border border-slate-300 dark:border-[#394553] text-slate-900 dark:text-[#F0F3F6] rounded-lg focus:outline-none focus:ring-2 focus:ring-[#536273]"
              />
            </div>

            <div className="space-y-5">
              {ACADEMIC_STREAM_CATALOG.map((group) => {
                const filtered = group.subjects.filter(
                  (s) =>
                    !query ||
                    s.toLowerCase().includes(query) ||
                    group.category.toLowerCase().includes(query)
                );
                if (filtered.length === 0) return null;

                return (
                  <div
                    key={group.category}
                    className="border-t border-slate-100 dark:border-slate-700/60 pt-4 first:border-t-0 first:pt-0"
                  >
                    <h3 className="text-sm font-semibold text-slate-900 dark:text-white">
                      {group.category}
                    </h3>
                    <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5 mb-2.5">
                      {group.description}
                    </p>
                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                      {filtered.map((subj) => {
                        const alreadyAdded = existingLower.has(subj.toLowerCase());
                        return (
                          <button
                            key={`${group.category}-${subj}`}
                            type="button"
                            disabled={alreadyAdded}
                            onClick={() => handlePickSuggestion(subj, group.category)}
                            className={`flex items-center justify-between px-3 py-2 text-left text-sm border rounded-lg transition-colors ${
                              alreadyAdded
                                ? 'bg-slate-50 dark:bg-slate-900 border-slate-200 dark:border-slate-800 text-slate-400 dark:text-slate-600 cursor-not-allowed'
                                : 'bg-white dark:bg-[#20262E] border-slate-200 dark:border-[#394553] text-slate-800 dark:text-[#F0F3F6] hover:border-slate-400 dark:hover:border-[#A8B5C4]'
                            }`}
                          >
                            <span className="truncate pr-2">{subj}</span>
                            <span className="text-xs font-medium shrink-0 text-slate-700 dark:text-[#A8B5C4]">
                              {alreadyAdded ? 'Added' : 'Add'}
                            </span>
                          </button>
                        );
                      })}
                    </div>
                  </div>
                );
              })}
            </div>
          </div>
        )}
      </motion.div>
    </div>
  );
}

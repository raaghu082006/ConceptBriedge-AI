import {
  BarChart3,
  BookOpen,
  CalendarClock,
  ClipboardCheck,
  CreditCard,
  FolderKanban,
  LayoutDashboard,
  Mic,
  Network,
  Settings,
  Upload,
  X,
} from 'lucide-react';
import { BrandMark } from './BrandMark';
import type { AppSection } from './TopBar';

interface SidebarNavProps {
  activeSection: AppSection;
  collapsed: boolean;
  mobileOpen: boolean;
  onCloseMobile: () => void;
  onNavigate: (section: AppSection) => void;
}

const NAV_GROUPS: Array<{
  title: string;
  items: Array<{ id: AppSection; label: string; icon: React.ComponentType<{ className?: string }> }>;
}> = [
  {
    title: 'Core',
    items: [
      { id: 'dashboard', label: 'Dashboard', icon: LayoutDashboard },
      { id: 'subjects', label: 'My Subjects', icon: FolderKanban },
      { id: 'graph', label: 'Knowledge Graph', icon: Network },
      { id: 'study', label: 'Study Workspace', icon: BookOpen },
    ],
  },
  {
    title: 'Mastery & AI',
    items: [
      { id: 'practice', label: 'Practice Zone', icon: ClipboardCheck },
      { id: 'planner', label: 'Revision Planner', icon: CalendarClock },
      { id: 'analytics', label: 'Analytics', icon: BarChart3 },
      { id: 'tutor', label: 'AI Voice Tutor', icon: Mic },
    ],
  },
  {
    title: 'Workspace',
    items: [
      { id: 'upload', label: 'Upload Materials', icon: Upload },
      { id: 'pricing', label: 'Subscription & Plans', icon: CreditCard },
      { id: 'settings', label: 'Settings', icon: Settings },
    ],
  },
];

export function SidebarNav({
  activeSection,
  collapsed,
  mobileOpen,
  onCloseMobile,
  onNavigate,
}: SidebarNavProps) {
  function renderNavContent(isMobileDrawer: boolean) {
    const isCompact = !isMobileDrawer && collapsed;
    return (
      <div className="flex flex-col h-full bg-white dark:bg-[#1C2129] border-r border-slate-200 dark:border-[#394553]">
        <div
          className={`h-16 px-4 flex items-center justify-between border-b border-slate-200 dark:border-[#394553] shrink-0 ${
            isCompact ? 'justify-center px-2' : ''
          }`}
        >
          <button
            type="button"
            onClick={() => {
              onNavigate('dashboard');
              if (isMobileDrawer) onCloseMobile();
            }}
            className="text-left focus-visible:outline-2 rounded-lg"
          >
            <BrandMark size={28} compact={isCompact} />
          </button>
          {isMobileDrawer && (
            <button
              type="button"
              onClick={onCloseMobile}
              aria-label="Close navigation drawer"
              className="p-1.5 rounded-lg text-slate-600 dark:text-[#A3ADBA] hover:bg-slate-100 dark:hover:bg-[#252D37]"
            >
              <X className="w-4 h-4" />
            </button>
          )}
        </div>

        <nav aria-label="Sidebar navigation" className="flex-1 overflow-y-auto px-3 py-4 space-y-5">
          {NAV_GROUPS.map((group) => (
            <div key={group.title} className="space-y-1">
              {!isCompact && (
                <div className="px-2.5 pb-1 text-[10px] font-semibold uppercase tracking-widest text-slate-500 dark:text-[#7D8B99]">
                  {group.title}
                </div>
              )}
              {group.items.map((item) => {
                const Icon = item.icon;
                const active = activeSection === item.id;
                return (
                  <button
                    key={item.id}
                    type="button"
                    data-testid={`nav-${item.id}`}
                    aria-current={active ? 'page' : undefined}
                    title={isCompact ? item.label : undefined}
                    onClick={() => {
                      onNavigate(item.id);
                      if (isMobileDrawer) onCloseMobile();
                    }}
                    className={`w-full flex items-center ${
                      isCompact ? 'justify-center px-2' : 'gap-3 px-3'
                    } py-2.5 rounded-xl text-xs sm:text-[13px] font-medium transition-all ${
                      active
                        ? 'bg-slate-900 text-white dark:bg-[#2C3540] dark:text-[#F0F3F6] border border-slate-700 dark:border-[#536273] shadow-xs'
                        : 'text-slate-600 dark:text-[#A3ADBA] hover:text-slate-950 dark:hover:text-[#F0F3F6] hover:bg-slate-100 dark:hover:bg-[#252D37]/80 border border-transparent'
                    }`}
                  >
                    <Icon
                      className={`w-4 h-4 shrink-0 ${
                        active ? 'text-slate-100 dark:text-[#A8B5C4]' : 'text-slate-500 dark:text-[#8E9BAA]'
                      }`}
                    />
                    {!isCompact && <span className="truncate">{item.label}</span>}
                  </button>
                );
              })}
            </div>
          ))}
        </nav>

        {!isCompact && (
          <div className="p-3.5 m-3 rounded-xl bg-slate-50 dark:bg-[#20262E] border border-slate-200 dark:border-[#394553]">
            <div className="text-[11px] font-semibold text-slate-800 dark:text-[#F0F3F6]">
              Local Extraction Active
            </div>
            <p className="text-[11px] text-slate-500 dark:text-[#A3ADBA] mt-0.5 leading-snug">
              PDF, PPTX &amp; images process locally with zero LLM document reads.
            </p>
          </div>
        )}
      </div>
    );
  }

  return (
    <>
      {/* Desktop persistent sidebar */}
      <aside
        className={`hidden lg:block shrink-0 transition-all duration-200 ${
          collapsed ? 'w-[74px]' : 'w-64'
        }`}
      >
        <div className="sticky top-0 h-screen">{renderNavContent(false)}</div>
      </aside>

      {/* Mobile slide-over drawer */}
      {mobileOpen && (
        <div className="fixed inset-0 z-40 lg:hidden flex">
          <div
            className="fixed inset-0 bg-[#0d1014]/75 backdrop-blur-xs"
            onClick={onCloseMobile}
            aria-hidden="true"
          />
          <aside className="relative z-50 w-72 max-w-[82vw] h-full shadow-2xl">
            {renderNavContent(true)}
          </aside>
        </div>
      )}
    </>
  );
}

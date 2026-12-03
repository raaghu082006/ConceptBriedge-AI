interface BrandMarkProps {
  size?: number;
  showWordmark?: boolean;
  subtitle?: string;
  compact?: boolean;
}

export function BrandMark({
  size = 36,
  showWordmark = true,
  subtitle,
  compact = false,
}: BrandMarkProps) {
  return (
    <span className="inline-flex items-center gap-2.5 select-none">
      <svg
        width={size}
        height={size}
        viewBox="0 0 64 64"
        fill="none"
        xmlns="http://www.w3.org/2000/svg"
        role="img"
        aria-label="ConceptBridge AI emblem"
        className="shrink-0 rounded-xl shadow-sm"
      >
        <rect
          x="2.5"
          y="2.5"
          width="59"
          height="59"
          rx="15"
          fill="#171B21"
          stroke="#536273"
          strokeWidth="2.5"
        />
        {/* Open knowledge base book planes */}
        <path
          d="M13 43.5C19 39.5 25.5 39.5 32 43.5C38.5 39.5 45 39.5 51 43.5V47.5C45 43.8 38.5 43.8 32 47.5C25.5 43.8 19 43.8 13 47.5V43.5Z"
          fill="#252D37"
          stroke="#A8B5C4"
          strokeWidth="1.8"
          strokeLinejoin="round"
        />
        {/* Arched neural concept bridge */}
        <path
          d="M16.5 37.5C20.5 24 43.5 24 47.5 37.5"
          stroke="#35BFA0"
          strokeWidth="2.8"
          strokeLinecap="round"
        />
        <path
          d="M22.5 36L32 19L41.5 36"
          stroke="#A8B5C4"
          strokeWidth="2"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
        <line
          x1="32"
          y1="19"
          x2="32"
          y2="41"
          stroke="#536273"
          strokeWidth="1.8"
          strokeDasharray="2.5 2.5"
        />
        {/* Connected Concept & AI Nodes */}
        <circle cx="16.5" cy="37.5" r="4" fill="#20262E" stroke="#A8B5C4" strokeWidth="2.2" />
        <circle cx="47.5" cy="37.5" r="4" fill="#20262E" stroke="#A8B5C4" strokeWidth="2.2" />
        <circle cx="32" cy="18.5" r="5" fill="#35BFA0" stroke="#171B21" strokeWidth="2" />
      </svg>

      {showWordmark && (
        <span className="flex flex-col leading-none text-left">
          <span
            className={`font-display font-bold tracking-tight whitespace-nowrap ${
              compact ? 'text-base' : 'text-lg'
            } text-slate-900 dark:text-[#F0F3F6]`}
          >
            ConceptBridge{' '}
            <span className="text-[#19997C] dark:text-[#35BFA0]">AI</span>
          </span>
          {subtitle && (
            <span className="text-[11px] font-medium text-slate-500 dark:text-[#A3ADBA] mt-0.5">
              {subtitle}
            </span>
          )}
        </span>
      )}
    </span>
  );
}

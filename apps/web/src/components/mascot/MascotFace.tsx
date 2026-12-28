/** Dex beside the wordmark: the same drawing as app/icon.svg, with a lid that lifts on hover. */
export const MascotFace = ({ size }: { size: number }) => (
  <svg width={size} height={size} viewBox="0 0 64 64" className="mascot shrink-0" aria-hidden>
    <rect x="8" y="21" width="48" height="37" rx="8" fill="#e9b478" />
    <g className="mascot-eyes">
      <circle cx="23" cy="40" r="5.5" fill="#0d1526" />
      <circle cx="41" cy="40" r="5.5" fill="#0d1526" />
      <circle cx="25" cy="38" r="1.8" fill="#fff" />
      <circle cx="43" cy="38" r="1.8" fill="#fff" />
    </g>
    <path d="M27 49.5Q32 53.5 37 49.5" fill="none" stroke="#0d1526" strokeWidth="2.6" strokeLinecap="round" />
    <g className="mascot-lid">
      <rect x="4" y="12" width="56" height="14" rx="6" fill="#c98a4b" />
      <rect x="26" y="12" width="12" height="14" fill="#f4d3a6" />
    </g>
  </svg>
);

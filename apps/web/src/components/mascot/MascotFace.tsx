/** Dex beside the wordmark: the same drawing as app/icon.svg, which waves its arms on hover. */
export const MascotFace = ({ size }: { size: number }) => (
  <svg width={size} height={size} viewBox="0 0 64 64" className="mascot shrink-0" aria-hidden>
    <g className="mascot-legs" fill="none" stroke="var(--oct-arm)" strokeWidth="7.5" strokeLinecap="round">
      <path d="M17 42C16 52 9 49 6 56" />
      <path d="M27 44C27 53 24 54 22 59" />
      <path d="M37 44C37 53 40 54 42 59" />
      <path d="M47 42C48 52 55 49 58 56" />
    </g>
    <path d="M9 44C0-9 64-9 55 44C49 52 15 52 9 44Z" fill="var(--oct)" />
    <g className="mascot-eyes">
      <circle cx="22.5" cy="27" r="8" fill="#fff" />
      <circle cx="41.5" cy="27" r="8" fill="#fff" />
      <circle cx="23.5" cy="27.5" r="4.7" fill="#0d1526" />
      <circle cx="40.5" cy="27.5" r="4.7" fill="#0d1526" />
    </g>
    <path d="M27 39Q32 43.5 37 39" fill="none" stroke="#0d1526" strokeWidth="2.8" strokeLinecap="round" />
  </svg>
);

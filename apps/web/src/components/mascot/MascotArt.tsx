import type { SVGProps } from "react";
import { cn } from "@/lib/utils";

export type Mood = "happy" | "worried" | "cheer" | "lost" | "busy";

const INK = "#0d1526";
const MOUTH: Record<Mood, string> = {
  happy: "M54 56Q60 61.5 66 56",
  worried: "M54.5 59.5Q60 54.5 65.5 59.5",
  cheer: "M53.5 55Q60 66 66.5 55Z",
  lost: "M55.5 58H64.5",
  busy: "M57 58.5Q60 56 63 58.5",
};

function Package({ x, y, bad }: { x: number; y: number; bad?: boolean }) {
  return (
    <g className={bad ? "mascot-bad" : undefined}>
      <rect x={x - 9} y={y - 9} width="18" height="18" rx="3" fill={bad ? "#d61f2a" : "#e9b478"} />
      <rect x={x - 9} y={y - 9} width="18" height="5.5" rx="2.5" fill={bad ? "#a5121c" : "#c98a4b"} />
      {bad && <path d={`M${x} ${y - 1.5}v4M${x} ${y + 5.8}v.1`} stroke="#fff" strokeWidth="2.4" strokeLinecap="round" />}
    </g>
  );
}

export interface ArtProps extends SVGProps<SVGSVGElement> {
  size: number;
  mood?: Mood;
  /** One of the packages it holds is vulnerable: shown at once when worried, otherwise when it lifts the arm. */
  finds?: boolean;
  lifted?: boolean;
  /** Paler blue, for use on the accent colour. */
  light?: boolean;
}

/** Dex, an octopus holding one project's packages. The drawing alone; Mascot makes it react. */
export function MascotArt({ size, mood = "happy", finds, lifted, light, className, ...rest }: ArtProps) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 120 120"
      className={cn("mascot shrink-0", light && "mascot-light", className)}
      data-mood={mood}
      data-finds={finds || undefined}
      data-lifted={lifted || undefined}
      aria-hidden
      {...rest}
    >
      <g className="mascot-body">
        <g fill="none" stroke="var(--oct-arm)" strokeWidth="9.5" strokeLinecap="round">
          <g className="mascot-arm mascot-arm-2">
            <path d="M52 66C51 84 40 86 37 98" />
            <g stroke="none">
              <Package x={37} y={103} />
            </g>
          </g>
          <g className="mascot-arm mascot-arm-3">
            <path d="M68 66C69 84 80 86 83 98" />
            <g stroke="none">
              <Package x={83} y={103} />
            </g>
          </g>
          <g className="mascot-arm mascot-arm-1">
            <path d="M40 62C34 80 21 68 14 81" />
            <g stroke="none">
              <Package x={14} y={86} />
            </g>
          </g>
          <g className="mascot-arm mascot-arm-4">
            <path d="M80 62C86 80 99 68 106 81" />
            <g stroke="none">
              <Package x={106} y={86} />
              {finds && <Package x={106} y={86} bad />}
            </g>
          </g>
        </g>
        <g className="mascot-face">
          <path d="M27 67C16-3 104-3 93 67C86 77 34 77 27 67Z" fill="var(--oct)" />
          <ellipse cx="45" cy="23" rx="6.5" ry="4" fill="#fff" opacity=".35" transform="rotate(-30 45 23)" />
          <g className="mascot-eyes">
            <circle cx="47.5" cy="43" r="9.5" fill="#fff" />
            <circle cx="72.5" cy="43" r="9.5" fill="#fff" />
            <g className="mascot-pupils">
              <circle cx="47.5" cy="43.5" r="5.3" fill={INK} />
              <circle cx="72.5" cy="43.5" r="5.3" fill={INK} />
              <circle cx="49.4" cy="41.5" r="1.8" fill="#fff" />
              <circle cx="74.4" cy="41.5" r="1.8" fill="#fff" />
            </g>
          </g>
          {mood === "worried" && <path d="M39 32L51 28.5M81 32L69 28.5" stroke={INK} strokeWidth="2.8" strokeLinecap="round" />}
          <path d={MOUTH[mood]} fill={mood === "cheer" ? INK : "none"} stroke={INK} strokeWidth="2.6" strokeLinecap="round" strokeLinejoin="round" />
        </g>
      </g>
    </svg>
  );
}

/** Shown while something is being scanned. */
export function MascotBusy({ children }: { children: React.ReactNode }) {
  return (
    <p role="status" className="flex items-center gap-3 font-medium">
      <MascotArt size={64} mood="busy" />
      {children}
    </p>
  );
}

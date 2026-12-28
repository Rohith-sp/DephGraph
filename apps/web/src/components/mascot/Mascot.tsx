"use client";

import { useEffect, useRef, useState } from "react";
import { cn } from "@/lib/utils";

export type Mood = "happy" | "worried" | "lost";

const INK = "#0d1526";
const MOUTH: Record<Mood, string> = {
  happy: "M51 91Q60 99 69 91",
  worried: "M52 95Q60 88 68 95",
  lost: "M54 93H66",
};

interface Props {
  size?: number;
  mood?: Mood;
  /** What Dex says, one line per press. */
  lines?: string[];
  className?: string;
}

/** Dex, a package box that opens to show what came inside. Watches the pointer; press it to open it. */
export function Mascot({ size = 112, mood = "happy", lines = ["This is what one package brought with it."], className }: Props) {
  const svg = useRef<SVGSVGElement>(null);
  const [open, setOpen] = useState(false);
  const [hop, setHop] = useState(false);
  const [said, setSaid] = useState(-1);
  const line = said >= 0 ? lines[said % lines.length] : null;

  useEffect(() => {
    if (!window.matchMedia("(hover: hover)").matches) return;
    let frame = 0;
    const look = (e: PointerEvent) => {
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(() => {
        const el = svg.current;
        if (!el) return;
        const at = el.getBoundingClientRect();
        const dx = e.clientX - (at.left + at.width / 2);
        const dy = e.clientY - (at.top + at.height * 0.65);
        const far = Math.max(120, Math.hypot(dx, dy)); // near the box the eyes move less
        el.style.setProperty("--look-x", (dx / far).toFixed(2));
        el.style.setProperty("--look-y", (dy / far).toFixed(2));
      });
    };
    window.addEventListener("pointermove", look, { passive: true });
    return () => {
      cancelAnimationFrame(frame);
      window.removeEventListener("pointermove", look);
    };
  }, []);

  useEffect(() => {
    if (!open) return;
    const close = setTimeout(() => {
      setOpen(false);
      setSaid(-1);
    }, 5000);
    return () => clearTimeout(close);
  }, [open, said]);

  const next = useRef(0);
  const press = () => {
    setHop(true);
    setOpen(true);
    setSaid(next.current++);
  };

  return (
    <div className={cn("relative w-fit shrink-0", className)}>
      <p
        role="status"
        className={cn(
          "pointer-events-none absolute bottom-full right-0 z-10 mb-4 w-max max-w-[230px]",
          line && "mascot-bubble rounded-xl bg-card px-3.5 py-2.5 text-sm font-medium leading-snug text-fg shadow-[0_10px_30px_-8px_#14295766] ring-1 ring-[#b9cbf0]",
        )}
        key={said}
      >
        {line}
      </p>
      <button type="button" onClick={press} aria-label="Dex, the DephGraph box. Press to open it." className="mascot-host block cursor-pointer rounded-2xl">
        <svg
          ref={svg}
          width={size}
          height={size}
          viewBox="0 0 120 120"
          className="mascot"
          data-mood={mood}
          data-open={open || undefined}
          data-hop={hop || undefined}
          onAnimationEnd={(e) => e.animationName === "mascot-hop" && setHop(false)}
          aria-hidden
        >
          <g className="mascot-shadow">
            <ellipse cx="60" cy="114" rx="37" ry="4.5" fill="#0d1526" opacity=".16" />
          </g>
          <g className="mascot-body">
            {/* What was in the box: one package and the two it needs. Drawn first, so it rises from behind. */}
            <g className="mascot-inside" strokeWidth="3">
              <path pathLength={1} d="M48 20L31 33M48 20L66 31" stroke="#8fb0ff" fill="none" />
              <g>
                <circle cx="48" cy="17" r="9" fill="#2f62ea" stroke="#fff" />
              </g>
              <g>
                <circle cx="28" cy="35" r="7" fill="#fff" stroke="#2f62ea" />
              </g>
              <g>
                <circle cx="68" cy="33" r="7" fill={mood === "worried" ? "#d61f2a" : "#fff"} stroke={mood === "worried" ? "#fff" : "#2f62ea"} />
              </g>
            </g>
            <rect x="32" y="104" width="17" height="9" rx="4.5" fill="#8a5a2b" />
            <rect x="71" y="104" width="17" height="9" rx="4.5" fill="#8a5a2b" />
            <rect x="19" y="48" width="82" height="60" rx="12" fill="#e9b478" />
            <path d="M19 88H101V96A12 12 0 0 1 89 108H31A12 12 0 0 1 19 96Z" fill="#dca063" />
            <g className="mascot-face">
              <ellipse cx="31.5" cy="87" rx="5" ry="3.2" fill="#f08a6c" opacity=".7" />
              <ellipse cx="88.5" cy="87" rx="5" ry="3.2" fill="#f08a6c" opacity=".7" />
              <g className="mascot-eyes">
                <ellipse cx="45" cy="74" rx="9.5" ry="10.5" fill="#fff" />
                <ellipse cx="75" cy="74" rx="9.5" ry="10.5" fill="#fff" />
                <g className="mascot-pupils">
                  <circle cx="45" cy="75" r="5.6" fill={INK} />
                  <circle cx="75" cy="75" r="5.6" fill={INK} />
                  <circle cx="47" cy="72.8" r="1.8" fill="#fff" />
                  <circle cx="77" cy="72.8" r="1.8" fill="#fff" />
                </g>
              </g>
              {mood === "worried" && <path d="M36 62L50 58M84 62L70 58" stroke={INK} strokeWidth="3" strokeLinecap="round" />}
              <path d={MOUTH[mood]} fill="none" stroke={INK} strokeWidth="3" strokeLinecap="round" />
            </g>
            <g className="mascot-lid">
              <rect x="13" y="38" width="94" height="17" rx="7" fill="#c98a4b" />
              <rect x="51" y="38" width="18" height="17" fill="#f4d3a6" />
            </g>
          </g>
        </svg>
      </button>
    </div>
  );
}

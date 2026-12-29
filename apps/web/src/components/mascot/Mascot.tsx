"use client";

import { useEffect, useRef, useState } from "react";
import { type ArtProps, MascotArt } from "@/components/mascot/MascotArt";
import { cn } from "@/lib/utils";

interface Props extends Pick<ArtProps, "mood" | "finds" | "light"> {
  size?: number;
  /** What Dex says, one line per press. */
  lines?: string[];
  /** Lift the arm once by itself, shortly after the page loads. */
  play?: boolean;
  /** Speak from the side (below on phones), where text sits right above. */
  aside?: boolean;
  className?: string;
}

/** Dex, the octopus. Watches the pointer; press it and it lifts a package and says something. */
export function Mascot({ size = 112, mood = "happy", finds, light, play, aside, lines = ["I hold every package your project uses."], className }: Props) {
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
        const dy = e.clientY - (at.top + at.height * 0.36);
        const far = Math.max(120, Math.hypot(dx, dy)); // near Dex the eyes move less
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

  useEffect(() => {
    if (!play) return;
    const start = setTimeout(() => setOpen(true), 1200);
    return () => clearTimeout(start);
  }, [play]);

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
          "pointer-events-none absolute z-10 w-max max-w-[230px]",
          aside ? "right-0 top-full mt-2 lg:bottom-auto lg:left-full lg:right-auto lg:top-1/2 lg:ml-4 lg:mt-0" : "bottom-full right-0 mb-4",
        )}
      >
        <span
          key={said}
          className={cn("block", line && "mascot-bubble rounded-xl bg-card px-3.5 py-2.5 text-sm font-medium leading-snug text-fg shadow-[0_10px_30px_-8px_#14295766] ring-1 ring-[#b9cbf0]")}
        >
          {line}
        </span>
      </p>
      <button type="button" onClick={press} aria-label="Dex, the DephGraph octopus. Press to hear from it." className="block cursor-pointer rounded-2xl">
        <MascotArt
          ref={svg}
          size={size}
          mood={mood}
          finds={finds}
          light={light}
          lifted={open}
          data-hop={hop || undefined}
          onAnimationEnd={(e) => e.animationName === "mascot-hop" && setHop(false)}
        />
      </button>
    </div>
  );
}

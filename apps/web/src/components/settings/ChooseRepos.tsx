"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState, useTransition } from "react";
import { buttonVariants } from "@/components/ui/button";

/** Opens GitHub in a second tab and reloads the list when the user comes back to this one. */
export function ChooseRepos({ href }: { href: string }) {
  const router = useRouter();
  const [opened, setOpened] = useState(false);
  const [away, setAway] = useState(false);
  const [loading, start] = useTransition();
  useEffect(() => {
    if (!opened) return;
    const back = () => {
      if (document.visibilityState !== "visible") return;
      setAway(false);
      start(() => router.refresh());
    };
    document.addEventListener("visibilitychange", back);
    return () => document.removeEventListener("visibilitychange", back);
  }, [opened, router]);
  return (
    <div className="flex flex-wrap items-center gap-3">
      <p role="status" className="text-fg2">
        {loading ? "Updating the list…" : away ? "Save on GitHub, then come back to this tab." : ""}
      </p>
      <a
        href={href}
        target="_blank"
        rel="noreferrer"
        onClick={() => {
          setOpened(true);
          setAway(true);
        }}
        className={buttonVariants({ variant: "outline", size: "sm" })}
      >
        Choose repositories on GitHub
        <span className="sr-only"> (opens a new tab)</span>
      </a>
    </div>
  );
}

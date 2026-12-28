"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useRef } from "react";
import { MascotFace } from "@/components/mascot/MascotFace";
import { cn } from "@/lib/utils";

const LINKS = [
  { href: "/overview", label: "Overview" },
  { href: "/services", label: "Services" },
  { href: "/vulnerabilities", label: "Vulnerabilities" },
  { href: "/remediation", label: "Remediation" },
  { href: "/clusters", label: "Clusters" },
  { href: "/settings", label: "Settings" },
];

// Stays at the top while the page scrolls. On narrow screens the links are a second, scrolling row.
export function Navbar({ account }: { account: React.ReactNode }) {
  const path = usePathname();
  const nav = useRef<HTMLElement>(null);
  useEffect(() => {
    const row = nav.current;
    const link = row?.querySelector<HTMLElement>("[aria-current]");
    if (row && link) row.scrollLeft = link.offsetLeft - row.offsetLeft - (row.clientWidth - link.offsetWidth) / 2;
  }, [path]);
  return (
    <header className="sticky top-0 z-30 border-b border-[#c3d5fb] bg-gradient-to-r from-[#cfe0ff] to-side">
      <div className="mx-auto flex max-w-[1240px] flex-wrap items-center gap-x-6 px-[18px] pt-2 lg:h-[68px] lg:flex-nowrap lg:px-10 lg:pt-0">
        <Link href="/overview" className="mascot-host flex items-center gap-2 rounded-lg text-xl font-semibold tracking-[-0.03em]">
          <MascotFace size={36} />
          DephGraph
        </Link>
        <nav ref={nav} aria-label="Main" className="order-last -mx-1 flex w-full gap-1 overflow-x-auto px-1 py-2 lg:order-none lg:mx-0 lg:w-auto lg:flex-1 lg:overflow-visible">
          {LINKS.map(({ href, label }) => {
            const active = path.startsWith(href);
            return (
              <Link
                key={href}
                href={href}
                aria-current={active ? "page" : undefined}
                className={cn(
                  "flex h-10 shrink-0 items-center rounded-lg px-3 font-medium transition-colors",
                  active ? "bg-card text-fg" : "text-fg2 hover:bg-card/50 hover:text-fg",
                )}
              >
                {label}
              </Link>
            );
          })}
        </nav>
        <div className="ml-auto min-w-0">{account}</div>
      </div>
    </header>
  );
}

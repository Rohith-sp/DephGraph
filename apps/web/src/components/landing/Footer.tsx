import Link from "next/link";
import { MascotFace } from "@/components/mascot/MascotFace";

const COLUMNS = [
  {
    title: "Product",
    links: [
      { label: "What it does", href: "/#what-it-does" },
      { label: "Supported lockfiles", href: "/#lockfiles" },
      { label: "Clean-up", href: "/#clean-up" },
    ],
  },
  {
    title: "Account",
    links: [
      { label: "Sign in", href: "/login" },
      { label: "Create an account", href: "/register" },
      { label: "Reset your password", href: "/forgot-password" },
    ],
  },
  {
    title: "Open data and code",
    links: [
      { label: "OSV.dev vulnerabilities", href: "https://osv.dev" },
      { label: "deps.dev licences", href: "https://deps.dev" },
      { label: "Source on GitHub", href: "https://github.com/Rohith-sp/DephGraph" },
    ],
  },
];

const link = "inline-block py-1.5 text-white/75 underline-offset-4 transition-colors hover:text-white hover:underline";

export function Footer() {
  return (
    <footer className="bg-fg text-white [&_a:focus-visible]:outline-white">
      <div className="mx-auto grid max-w-[1280px] gap-x-10 gap-y-10 px-5 py-14 sm:grid-cols-3 sm:px-10 lg:grid-cols-[1.6fr_1fr_1fr_1fr]">
        <div className="sm:col-span-3 lg:col-span-1">
          <Link href="/" className="mascot-host inline-flex items-center gap-2.5 text-[22px] font-semibold tracking-[-0.035em]">
            <MascotFace size={44} />
            DephGraph
          </Link>
          <p className="mt-3 max-w-[22em] text-white/75">Know what every package brought with it, and what to upgrade first.</p>
        </div>
        {COLUMNS.map((c) => (
          <nav key={c.title} aria-label={c.title}>
            <h2 className="mb-2 text-base">{c.title}</h2>
            <ul>
              {c.links.map((l) => (
                <li key={l.label}>
                  {l.href.startsWith("https") ? (
                    <a href={l.href} target="_blank" rel="noreferrer" className={link}>
                      {l.label}
                    </a>
                  ) : (
                    <Link href={l.href} className={link}>
                      {l.label}
                    </Link>
                  )}
                </li>
              ))}
            </ul>
          </nav>
        ))}
      </div>
      <p className="mx-auto max-w-[1280px] px-5 sm:px-10">
        <span className="block border-t border-white/15 py-6 text-sm text-white/65">© {new Date().getFullYear()} DephGraph</span>
      </p>
    </footer>
  );
}

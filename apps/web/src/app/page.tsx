import Link from "next/link";
import { after } from "next/server";
import { Footer } from "@/components/landing/Footer";
import { Mascot } from "@/components/mascot/Mascot";
import { MascotFace } from "@/components/mascot/MascotFace";
import { ProductShot } from "@/components/landing/ProductShot";
import { Badge } from "@/components/ui/badge";
import { buttonVariants } from "@/components/ui/button";
import { wakeApi } from "@/lib/api";
import { cn } from "@/lib/utils";

// Rendered per visit, so that each one can wake the API before the visitor signs in.
export const dynamic = "force-dynamic";

const wrap = "mx-auto max-w-[1280px] px-5 sm:px-10";
const heading = "text-[32px] font-semibold leading-[1.08] tracking-[-0.04em] text-balance sm:text-[42px]";
const mini = "flex h-28 rounded-xl bg-raised px-5";
const chip = "rounded-[7px] px-2.5 py-1.5 font-medium";

const LOCKFILES = [
  "package-lock.json",
  "pnpm-lock.yaml",
  "yarn.lock",
  "poetry.lock",
  "uv.lock",
  "requirements.txt",
  "Cargo.lock",
  "go.mod",
];

const CLEANUP = [
  {
    title: "Packages you never use",
    text: "An optional Python or Node collector reports what your service loads. The rest are worth a look.",
  },
  {
    title: "Packages that do the same job",
    text: "Three date libraries in one service? DephGraph groups them so you can keep one.",
  },
  {
    title: "Licences to watch",
    text: "GPL and other copyleft licences show up even when an indirect package brings them in.",
  },
];

const Scan = ({ className }: { className?: string }) => (
  <Link href="/login" className={cn(buttonVariants({ size: "lg" }), className)}>
    Scan a project
  </Link>
);

function Feature({ title, text, children }: { title: string; text: string; children: React.ReactNode }) {
  return (
    <div>
      <div aria-hidden>{children}</div>
      <h2 className="mt-5 text-2xl tracking-[-0.025em]">{title}</h2>
      <p className="mt-1.5 text-[17px] text-fg2">{text}</p>
    </div>
  );
}

export default function LandingPage() {
  after(wakeApi);
  return (
    <>
      <header className="sticky top-0 z-30 bg-[#cfe0ff]">
        <div className={cn(wrap, "flex h-[72px] items-center justify-between")}>
          <Link href="/" className="mascot-host flex items-center gap-2 text-[22px] font-semibold tracking-[-0.035em]">
            <MascotFace size={40} />
            DephGraph
          </Link>
          <Link href="/login" className="py-2.5 text-[17px] font-medium underline-offset-4 hover:underline">
            Sign in
          </Link>
        </div>
      </header>
      <div className="bg-gradient-to-b from-[#cfe0ff] via-[#edf3ff] via-70% to-bg">
        <main className={cn(wrap, "grid items-center gap-12 pb-10 pt-6 lg:grid-cols-[1fr_1.08fr] lg:gap-6")}>
          <div>
            <h1 className="text-[44px] leading-none tracking-[-0.045em] text-balance sm:text-[64px] xl:text-[78px]">
              Find the risk you didn’t install
            </h1>
            <p className="mb-8 mt-6 max-w-[23em] text-xl leading-normal text-fg2">
              One package brings in dozens more. DephGraph finds the vulnerable ones and shows you what to upgrade.
            </p>
            <div className="flex items-end gap-7">
              <div className="flex flex-wrap gap-3">
                <Scan />
                {/* A plain link: the router would prefetch it, and so start the demo unasked. */}
                <a href="/demo" className={cn(buttonVariants({ size: "lg", variant: "outline" }))}>
                  Try the demo
                </a>
              </div>
              <Mascot
                size={148}
                finds
                play
                aside
                lines={[
                  "Hi, I’m Dex. I hold every package your project uses.",
                  "You didn’t install this one. Another package brought it in.",
                  "I check them all, so you know which one to upgrade.",
                ]}
              />
            </div>
          </div>
          <div role="img" aria-label="DephGraph listing the vulnerable packages of a service, and how uuid 1.2.2 arrived through handlebars and axios">
            <ProductShot />
          </div>
        </main>
      </div>

      <section id="what-it-does" aria-label="What it does" className={cn(wrap, "scroll-mt-16 grid gap-12 py-16 md:grid-cols-3 lg:gap-16 lg:py-20")}>
        <Feature title="Trace it" text="See the exact path from a vulnerable package to your service.">
          <div className={cn(mini, "items-center")}>
            <span className={cn(chip, "bg-card")}>handlebars</span>
            <span className="h-0.5 min-w-2 flex-1 bg-accent/30" />
            <span className={cn(chip, "bg-card")}>axios</span>
            <span className="h-0.5 min-w-2 flex-1 bg-accent/30" />
            <span className={cn(chip, "bg-crit text-white")}>uuid</span>
          </div>
        </Feature>
        <Feature title="Fix it" text="Start with the one upgrade that clears the most problems.">
          <div className={cn(mini, "flex-col justify-center gap-3")}>
            <div className="flex justify-between gap-3">
              <span className="font-medium">Upgrade werkzeug</span>
              <span className="text-fg2">22 of 48 fixed</span>
            </div>
            <div className="h-3 rounded-full bg-accent/20">
              <div className="h-3 w-[46%] rounded-full bg-accent" />
            </div>
          </div>
        </Feature>
        <Feature title="Keep it out" text="Check new packages in the pull request, before they merge.">
          <div className={cn(mini, "flex-col justify-center gap-3")}>
            <div className="flex justify-between gap-3">
              <span className="font-medium">werkzeug 2.0.1</span>
              <Badge variant="medium">Advisory</Badge>
            </div>
            <div className="flex justify-between gap-3">
              <span className="font-medium">lodash</span>
              <Badge className="bg-card">Pass</Badge>
            </div>
          </div>
        </Feature>
      </section>

      <section id="lockfiles" className="scroll-mt-[72px] bg-raised">
        <div className={cn(wrap, "grid items-center gap-8 py-14 md:grid-cols-2 md:gap-16 lg:py-20")}>
          <div>
            <h2 className={heading}>Works with the lockfile you already have</h2>
            <p className="mt-4 max-w-[32em] text-[17px] text-fg2">
              Pick a GitHub repository and share it with read access to its code. DephGraph checks every package against
              public vulnerability data from OSV.dev.
            </p>
          </div>
          <ul className="flex flex-wrap gap-2.5">
            {LOCKFILES.map((f) => (
              <li key={f} className="rounded-lg bg-card px-3.5 py-2.5 text-[17px] font-medium ring-1 ring-[#cddaf5]">
                {f}
              </li>
            ))}
          </ul>
        </div>
      </section>

      <section id="clean-up" className={cn(wrap, "scroll-mt-16 py-16 lg:py-24")}>
        <h2 className={heading}>It also finds what you can clean up</h2>
        <dl className="mt-8">
          {CLEANUP.map((c) => (
            <div key={c.title} className="grid gap-x-16 gap-y-1.5 border-t border-line py-5 md:grid-cols-2">
              <dt className="text-xl font-semibold tracking-[-0.02em]">{c.title}</dt>
              <dd className="text-[17px] text-fg2">{c.text}</dd>
            </div>
          ))}
        </dl>
      </section>

      <section className="bg-accent text-on-accent">
        <div className={cn(wrap, "flex flex-wrap items-center justify-between gap-6 py-12 lg:py-16")}>
          <h2 className={heading}>See what’s in your project</h2>
          <Scan className="bg-card text-fg hover:bg-raised" />
        </div>
      </section>
      <Footer />
    </>
  );
}

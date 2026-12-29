import { Suspense } from "react";
import { leaveDemo } from "@/app/actions";
import { Account } from "@/components/layout/Account";
import { Navbar } from "@/components/layout/Navbar";
import { PageSkeleton } from "@/components/layout/PageSkeleton";
import { Mascot } from "@/components/mascot/Mascot";
import { CreateTeam } from "@/components/settings/Forms";
import { getMe, inDemo } from "@/lib/api";

// Data comes from the live API per request; never prerender at build time.
export const dynamic = "force-dynamic";

async function Gate({ children }: { children: React.ReactNode }) {
  // If /me fails, render the page anyway: its own fetch then shows the error boundary.
  const me = await getMe().catch(() => null);
  if (me?.allowed === false) {
    return (
      <div className="max-w-xl space-y-4">
        <Mascot mood="worried" size={104} />
        <h1>Access restricted</h1>
        <p className="text-fg2">{me.reason ?? "Ask an admin for an invite."}</p>
      </div>
    );
  }
  if (me?.teams.length === 0) {
    return (
      <div className="max-w-xl space-y-4">
        <Mascot size={104} />
        <h1>No team yet</h1>
        <p className="text-fg2">Create the first team, or ask a team admin to invite you and sign in again.</p>
        <CreateTeam />
      </div>
    );
  }
  return children;
}

async function DemoNote() {
  if (!(await inDemo())) return null;
  return (
    <form action={leaveDemo} className="border-b border-line bg-med/20 px-[18px] py-2 text-center text-sm">
      You are looking at read-only sample data.{" "}
      <button type="submit" className="font-medium underline underline-offset-[3px]">
        Leave demo
      </button>
    </form>
  );
}

// The navbar goes out at once; only the page area waits for the API.
export default function DashboardLayout({ children }: { children: React.ReactNode }) {
  return (
    <div className="flex min-h-screen flex-col">
      <Navbar
        account={
          <Suspense>
            <Account />
          </Suspense>
        }
      />
      <Suspense>
        <DemoNote />
      </Suspense>
      <main className="mx-auto w-full max-w-[1240px] flex-1 px-[18px] pb-14 pt-7 lg:px-10 lg:pt-9">
        <Suspense fallback={<PageSkeleton />}>
          <Gate>{children}</Gate>
        </Suspense>
      </main>
    </div>
  );
}

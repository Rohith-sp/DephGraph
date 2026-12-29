"use client";

import { useRouter } from "next/navigation";
import { startTransition, useEffect } from "react";
import { Mascot } from "@/components/mascot/Mascot";
import { Button } from "@/components/ui/button";
import { report } from "@/lib/sentry";

// Production hides server error text behind a digest, so the message is fixed and the digest is the reference.
export default function DashboardError({ error, reset }: { error: Error & { digest?: string }; reset: () => void }) {
  const router = useRouter();
  // Server render errors carry a digest and are already reported on the server; this catches the rest.
  useEffect(() => {
    if (!error.digest) void report(error);
  }, [error]);
  // reset() alone only re-renders the client tree; the failed server render must be fetched again.
  const retry = () =>
    startTransition(() => {
      router.refresh();
      reset();
    });
  return (
    <div role="alert" className="max-w-xl space-y-4">
      <Mascot mood="worried" size={104} />
      <h1>Could not load this page</h1>
      <p className="text-fg2">Something went wrong loading this page. If the server was asleep it can take a few seconds to start, so try again. If it keeps failing, send the Ref below to your DephGraph admin.</p>
      {error.digest && <p className="text-xs text-fg3">Ref {error.digest}</p>}
      <Button onClick={retry}>Try again</Button>
    </div>
  );
}

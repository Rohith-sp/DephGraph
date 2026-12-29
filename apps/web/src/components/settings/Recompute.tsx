"use client";

import { useState, useTransition } from "react";
import { toast } from "sonner";
import { recomputeClusters } from "@/app/actions";
import { Button } from "@/components/ui/button";

/** Starts the grouping job. It runs outside this app for a few minutes, so there is no result to wait for. */
export function Recompute() {
  const [pending, start] = useTransition();
  const [started, setStarted] = useState(false);
  const run = () =>
    start(async () => {
      const r = await recomputeClusters();
      if (!r.ok) return void toast.error(r.error);
      setStarted(true);
      toast.success(r.value.status === "already_running" ? "Already grouping. Reload in a few minutes." : "Grouping started. Reload in a few minutes.");
    });
  return (
    <Button size="sm" variant="outline" disabled={pending || started} onClick={run}>
      {pending ? "Starting…" : started ? "Grouping started" : "Group again now"}
    </Button>
  );
}

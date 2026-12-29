"use client";

import { useRouter } from "next/navigation";
import { useState, useTransition } from "react";
import { toast } from "sonner";
import { deleteService, rescan } from "@/app/actions";
import { MascotBusy } from "@/components/mascot/MascotArt";
import { Button } from "@/components/ui/button";

export function ServiceActions({ serviceId, name, admin }: { serviceId: number; name: string; admin: boolean }) {
  const router = useRouter();
  const [asking, setAsking] = useState(false);
  const [pending, start] = useTransition();

  const check = () =>
    start(async () => {
      const r = await rescan(serviceId);
      if (!r.ok) return void toast.error(r.error);
      toast.success(`Checked ${r.value.packages_scanned} packages against OSV.dev`);
      router.refresh();
    });
  const remove = () =>
    start(async () => {
      const r = await deleteService(serviceId);
      if (!r.ok) return void toast.error(r.error);
      toast.success(`${name} removed`);
      router.replace("/services");
    });

  if (asking)
    return (
      <div role="alertdialog" aria-label={`Remove ${name}`} className="flex flex-wrap items-center gap-2">
        <span className="mr-1">Remove {name} and all its history?</span>
        <Button size="sm" disabled={pending} onClick={remove} className="bg-crit text-white hover:bg-crit/90">
          {pending ? "Removing…" : "Remove"}
        </Button>
        <Button size="sm" variant="outline" disabled={pending} onClick={() => setAsking(false)} autoFocus>
          Keep
        </Button>
      </div>
    );
  return (
    <div className="flex flex-wrap items-center gap-2">
      {pending && <MascotBusy>Checking every package…</MascotBusy>}
      <Button size="sm" variant="outline" disabled={pending} onClick={check}>
        {pending ? "Checking…" : "Check again now"}
      </Button>
      {admin && (
        <Button size="sm" variant="outline" className="text-crit hover:text-crit" disabled={pending} onClick={() => setAsking(true)}>
          Remove service
        </Button>
      )}
    </div>
  );
}

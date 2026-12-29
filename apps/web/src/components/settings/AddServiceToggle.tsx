"use client";

import { useState } from "react";
import { PageHeader } from "@/components/layout/PageHeader";
import { Button } from "@/components/ui/button";

/** Page heading with the "Add service" button; the form opens underneath. */
export function AddServiceToggle({ startOpen, children }: { startOpen: boolean; children: React.ReactNode }) {
  const [open, setOpen] = useState(startOpen);
  return (
    <>
      <PageHeader
        title="Services"
        actions={
          <Button size="sm" aria-expanded={open} aria-controls="add-service" onClick={() => setOpen(!open)}>
            {open ? "Close" : "Add service"}
          </Button>
        }
      />
      <div id="add-service" hidden={!open} className="mb-8">
        {children}
      </div>
    </>
  );
}

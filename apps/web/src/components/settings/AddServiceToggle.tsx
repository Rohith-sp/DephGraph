"use client";

import { useState } from "react";
import { Button } from "@/components/ui/button";

/** Page heading with the "Add service" button; the form opens underneath. */
export function AddServiceToggle({ startOpen, children }: { startOpen: boolean; children: React.ReactNode }) {
  const [open, setOpen] = useState(startOpen);
  return (
    <>
      <div className="mb-5 flex flex-wrap items-center justify-between gap-4">
        <h1>Services</h1>
        <Button aria-expanded={open} aria-controls="add-service" onClick={() => setOpen(!open)}>
          {open ? "Close" : "Add service"}
        </Button>
      </div>
      <div id="add-service" hidden={!open} className="mb-7">
        {children}
      </div>
    </>
  );
}

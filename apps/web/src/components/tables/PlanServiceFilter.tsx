"use client";

import { useRouter } from "next/navigation";
import { useOptimistic, useTransition } from "react";
import { Select } from "@/components/ui/select";
import type { Service } from "@/lib/types";

interface Props {
  teamId: number;
  services: Service[];
  selected?: number;
}

/** Limits the plan to one service. The choice lives in the address, so Back and links keep it. */
export function PlanServiceFilter({ teamId, services, selected }: Props) {
  const router = useRouter();
  const [value, setValue] = useOptimistic(selected ?? "");
  const [pending, start] = useTransition();
  return (
    <div className="mb-6 max-w-[20em]" aria-busy={pending}>
      <Select
        aria-label="Service"
        value={value}
        onChange={(e) => {
          const id = e.target.value;
          start(() => {
            setValue(id);
            router.push(`/remediation?team_id=${teamId}${id && `&service=${id}`}`, { scroll: false });
          });
        }}
      >
        <option value="">All services</option>
        {services.map((s) => (
          <option key={s.service_id} value={s.service_id}>
            {s.name}
          </option>
        ))}
      </Select>
    </div>
  );
}

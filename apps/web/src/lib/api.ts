import { cache } from "react";
import { createClient } from "@/lib/supabase/server";
import type { Me } from "@/lib/types";
import { apiBaseUrl, authDisabled } from "@/lib/runtime";

export class ApiError extends Error {
  constructor(
    message: string,
    public status: number,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

export { authDisabled };

const READ_TIMEOUT = 30_000; // a stuck API shows the error page instead of loading forever

// shortcut: server-only. Browser code never calls FastAPI directly (the dev token is server-only
// and the Supabase token would need a second client path); mutations go through server actions.
const baseUrl = apiBaseUrl;

async function token(): Promise<string | undefined> {
  if (authDisabled()) return process.env.DEV_API_TOKEN;
  const { data } = await (await createClient()).auth.getSession();
  return data.session?.access_token;
}

interface Envelope<T> {
  data: T | null;
  error: string | null;
}

export async function api<T>(
  path: string,
  init: { method?: "GET" | "POST" | "PATCH" | "DELETE"; body?: unknown } = {},
): Promise<T> {
  const jwt = await token();
  let res: Response;
  try {
    res = await fetch(`${baseUrl()}${path}`, {
      method: init.method ?? "GET",
      cache: "no-store",
      // Writes may import a whole repository; the platform limit bounds those.
      signal: (init.method ?? "GET") === "GET" ? AbortSignal.timeout(READ_TIMEOUT) : undefined,
      headers: {
        ...(jwt ? { Authorization: `Bearer ${jwt}` } : {}),
        ...(init.body ? { "Content-Type": "application/json" } : {}),
      },
      body: init.body ? JSON.stringify(init.body) : undefined,
    });
  } catch {
    throw new ApiError("API unreachable", 503);
  }
  const env = (await res.json().catch(() => null)) as Envelope<T> | null;
  if (!res.ok || !env || env.error !== null || env.data === null) {
    throw new ApiError(env?.error ?? `API error ${res.status}`, res.status);
  }
  return env.data;
}

// One /me call per request, shared by the layout (empty state) and the pages that list teams.
export const getMe = cache(() => api<Me>("/me"));

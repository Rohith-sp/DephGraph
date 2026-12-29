import { cache } from "react";
import { createClient } from "@/lib/supabase/server";
import { demoReply, demoRequested } from "@/lib/demo";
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

/** A visitor trying the public demo. A signed-in user never is, whatever cookie they still have. */
export const inDemo = async () => (await demoRequested()) && (authDisabled() || !(await token()));

interface Envelope<T> {
  data: T | null;
  error: string | null;
}

interface Init {
  method?: "GET" | "POST" | "PATCH" | "DELETE";
  body?: unknown;
}

type Reply = { status: number; body: unknown };

async function send(jwt: string | undefined, path: string, init: Init, timeout?: number): Promise<Reply> {
  try {
    const res = await fetch(`${baseUrl()}${path}`, {
      method: init.method ?? "GET",
      cache: "no-store",
      signal: timeout ? AbortSignal.timeout(timeout) : undefined,
      headers: {
        ...(jwt ? { Authorization: `Bearer ${jwt}` } : {}),
        ...(init.body ? { "Content-Type": "application/json" } : {}),
      },
      body: init.body ? JSON.stringify(init.body) : undefined,
    });
    return { status: res.status, body: await res.json().catch(() => null) };
  } catch {
    throw new ApiError("API unreachable", 503);
  }
}

function unwrap<T>({ status, body }: Reply): T {
  const env = body as Envelope<T> | null;
  if (status >= 400 || !env || env.error !== null || env.data === null) {
    throw new ApiError(env?.error ?? `API error ${status}`, status);
  }
  return env.data;
}

type Waiting = { path: string; resolve: (r: Reply) => void; reject: (e: unknown) => void };
const queues = new Map<string | undefined, Waiting[]>(); // per token: callers never share a request
const MAX_BATCH = 10; // POST /batch accepts this many

async function flush(jwt: string | undefined, waiting: Waiting[]) {
  const alone = (w: Waiting) => send(jwt, w.path, {}, READ_TIMEOUT).then(w.resolve, w.reject);
  if (waiting.length === 1) return alone(waiting[0]);
  try {
    const reply = await send(jwt, "/batch", { method: "POST", body: { paths: waiting.map((w) => w.path) } }, READ_TIMEOUT);
    // An API deployed before /batch existed: the two projects deploy separately.
    if (reply.status === 404) return void waiting.forEach(alone);
    const items = unwrap<Reply[]>(reply);
    waiting.forEach((w, i) => w.resolve(items[i]));
  } catch (e) {
    waiting.forEach((w) => w.reject(e));
  }
}

/** Reads made at about the same time travel in one request: separate ones can each wait for their own
 *  API instance to start. */
function read(jwt: string | undefined, path: string): Promise<Reply> {
  return new Promise((resolve, reject) => {
    let queue = queues.get(jwt);
    if (!queue) {
      const fresh: Waiting[] = [];
      queue = fresh;
      queues.set(jwt, fresh);
      setTimeout(() => {
        queues.delete(jwt);
        for (let i = 0; i < fresh.length; i += MAX_BATCH) void flush(jwt, fresh.slice(i, i + MAX_BATCH));
      }, 2);
    }
    queue.push({ path, resolve, reject });
  });
}

export async function api<T>(path: string, init: Init = {}): Promise<T> {
  if (await inDemo()) return unwrap<T>(demoReply(path, init.method ?? "GET"));
  const jwt = await token();
  // Writes may import a whole repository, so only reads have a time limit.
  return unwrap<T>(await ((init.method ?? "GET") === "GET" ? read(jwt, path) : send(jwt, path, init)));
}

/** Starts an idle API while the visitor is still on a public page. Fire and forget. */
export const wakeApi = () => fetch(`${baseUrl()}/health`, { cache: "no-store" }).then(
  () => undefined,
  () => undefined,
);

// One /me call per request, shared by the layout (empty state) and the pages that list teams.
export const getMe = cache(() => api<Me>("/me"));

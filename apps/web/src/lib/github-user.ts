import { cookies } from "next/headers";
import { createClient } from "@/lib/supabase/server";
import { authDisabled } from "@/lib/runtime";

// Sign-in goes through the DephGraph GitHub App, so the token GitHub hands back can only see
// repositories the App is installed on and this user can open. It is kept in an httpOnly cookie
// (never sent to browser code or to FastAPI) and is tied to the user it was issued for.
const COOKIE = "gh_user_token";
const API = "https://api.github.com";
const MAX_INSTALLATIONS = 10;
const MAX_PAGES = 5; // 100 repositories each

const INSTALL_URL = `https://github.com/apps/${process.env.GITHUB_APP_SLUG ?? "dephgraph-rohith"}/installations/new`;

export interface Repo {
  id: number;
  full_name: string;
  url: string;
  private: boolean;
}
export type RepoList =
  | { status: "disconnected" }
  | { status: "error" }
  | { status: "ok"; truncated: boolean; repos: Repo[]; manageUrl: string };

export async function saveGitHubToken(userId: string, token: string) {
  (await cookies()).set(COOKIE, `${userId}:${token}`, {
    httpOnly: true,
    secure: process.env.NODE_ENV === "production",
    sameSite: "lax",
    path: "/",
    maxAge: 8 * 60 * 60, // GitHub App user tokens expire after eight hours
  });
}

export async function clearGitHubToken() {
  (await cookies()).delete(COOKIE);
}

async function gitHubToken(): Promise<string | null> {
  if (authDisabled()) return null;
  const value = (await cookies()).get(COOKIE)?.value;
  if (!value) return null;
  const { data } = await (await createClient()).auth.getClaims();
  const at = value.indexOf(":");
  // Someone else signed in on this browser since: the token is not theirs.
  return data?.claims.sub === value.slice(0, at) ? value.slice(at + 1) : null;
}

class Unauthorized extends Error {}

async function get<T>(token: string, path: string): Promise<T> {
  const res = await fetch(`${API}${path}`, {
    cache: "no-store",
    signal: AbortSignal.timeout(10_000),
    headers: {
      Accept: "application/vnd.github+json",
      "X-GitHub-Api-Version": "2022-11-28",
      Authorization: `Bearer ${token}`,
    },
  });
  if (res.status === 401) throw new Unauthorized();
  if (!res.ok) throw new Error(`GitHub ${res.status}`);
  return (await res.json()) as T;
}

async function pages<T>(token: string, path: string, key: string, maxPages: number) {
  const items: T[] = [];
  for (let page = 1; page <= maxPages; page++) {
    const batch = (await get<Record<string, T[]>>(token, `${path}?per_page=100&page=${page}`))[key] ?? [];
    items.push(...batch);
    if (batch.length < 100) return { items, truncated: false };
  }
  return { items, truncated: true };
}

/** Repositories shared with DephGraph that the signed-in user can write to. */
export async function listRepos(): Promise<RepoList> {
  const token = await gitHubToken();
  if (!token) return { status: "disconnected" };
  try {
    const [me, all] = await Promise.all([
      get<{ id: number }>(token, "/user"),
      pages<{ id: number; html_url: string; suspended_at: string | null; account: { id: number } | null }>(
        token,
        "/user/installations",
        "installations",
        1,
      ),
    ]);
    const active = all.items.filter((i) => !i.suspended_at);
    const lists = await Promise.all(
      active
        .slice(0, MAX_INSTALLATIONS)
        .map((i) =>
          pages<{ id: number; full_name: string; html_url: string; private: boolean; permissions?: { push?: boolean } }>(
            token,
            `/user/installations/${i.id}/repositories`,
            "repositories",
            MAX_PAGES,
          ),
        ),
    );
    const repos = lists
      .flatMap((l) => l.items)
      .filter((r) => r.permissions?.push !== false) // the API refuses repositories the user cannot write to
      .map((r) => ({ id: r.id, full_name: r.full_name, url: r.html_url, private: r.private }))
      .sort((a, b) => a.full_name.localeCompare(b.full_name));
    return {
      status: "ok",
      truncated: all.truncated || active.length > MAX_INSTALLATIONS || lists.some((l) => l.truncated),
      repos,
      // Straight to the repository choice when the App is only on the user's own account; GitHub asks which one
      // otherwise. The list also holds installations of people who share a repository with the user, and GitHub
      // answers 404 for the settings of those.
      manageUrl: all.items.length === 1 && all.items[0].account?.id === me.id ? all.items[0].html_url : INSTALL_URL,
    };
  } catch (e) {
    return { status: e instanceof Unauthorized ? "disconnected" : "error" };
  }
}

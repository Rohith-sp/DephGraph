"use server";

import { revalidatePath } from "next/cache";
import { cookies } from "next/headers";
import { redirect } from "next/navigation";
import { api } from "@/lib/api";
import { clearGitHubToken } from "@/lib/github-user";
import { DEMO_COOKIE } from "@/lib/runtime";
import { bad, run, type Result } from "@/lib/run";
import { createClient } from "@/lib/supabase/server";
import type { ActionStatus, Advisory, CreatedToken, FixPr, PlanAction, RemediationPlan, ScanResult } from "@/lib/types";

export async function signOut() {
  await (await createClient()).auth.signOut();
  await clearGitHubToken();
  redirect("/login");
}

export async function leaveDemo() {
  (await cookies()).delete(DEMO_COOKIE);
  redirect("/");
}

const STATUSES: ActionStatus[] = ["DONE", "SKIPPED", "PENDING"];
const ROLES = ["member", "admin"];

export async function savePlan(teamId: number): Promise<Result<RemediationPlan>> {
  if (!Number.isInteger(teamId)) return bad;
  return mutate<RemediationPlan>("/remediation/plan", "POST", { team_id: teamId });
}

export async function setActionStatus(planId: number, seq: number, status: ActionStatus): Promise<Result<PlanAction>> {
  if (!Number.isInteger(planId) || !Number.isInteger(seq) || !STATUSES.includes(status)) return bad;
  return mutate<PlanAction>(`/remediation/plan/${planId}/actions/${seq}`, "PATCH", { status });
}

// The API validates everything; these only refuse malformed ids so a path
// can never be assembled from user text. Each refreshes the pages that list the data.
async function mutate<T>(path: string, method: "POST" | "PATCH" | "DELETE", body?: unknown): Promise<Result<T>> {
  const r = await run(() => api<T>(path, { method, body }));
  if (r.ok) revalidatePath("/", "layout");
  return r;
}

export const createTeam = async (name: string, slug: string) =>
  mutate<unknown>("/teams", "POST", { name, slug });

export async function inviteMember(teamId: number, email: string, role: string) {
  if (!Number.isInteger(teamId) || !ROLES.includes(role)) return bad;
  return mutate<unknown>(`/teams/${teamId}/invites`, "POST", { email, role });
}

export async function removeInvite(teamId: number, email: string) {
  if (!Number.isInteger(teamId)) return bad;
  return mutate<unknown>(`/teams/${teamId}/invites/${encodeURIComponent(email)}`, "DELETE");
}

const UUID = /^[0-9a-f-]{36}$/i;

export async function setMemberRole(teamId: number, userId: string, role: string) {
  if (!Number.isInteger(teamId) || !UUID.test(userId) || !ROLES.includes(role)) return bad;
  return mutate<unknown>(`/teams/${teamId}/members/${userId}`, "PATCH", { role });
}

export async function removeMember(teamId: number, userId: string) {
  if (!Number.isInteger(teamId) || !UUID.test(userId)) return bad;
  return mutate<unknown>(`/teams/${teamId}/members/${userId}`, "DELETE");
}

export async function addService(teamId: number, repoUrl: string, name: string, rootPath: string) {
  if (!Number.isInteger(teamId)) return bad;
  return mutate<unknown>("/services", "POST", {
    team_id: teamId,
    repo_url: repoUrl,
    root_path: rootPath,
    ...(name.trim() ? { name } : {}),
  });
}

export async function createToken(serviceId: number, name: string): Promise<Result<CreatedToken>> {
  if (!Number.isInteger(serviceId)) return bad;
  return mutate<CreatedToken>(`/services/${serviceId}/tokens`, "POST", { name });
}

export async function revokeToken(serviceId: number, tokenId: number) {
  if (!Number.isInteger(serviceId) || !Number.isInteger(tokenId)) return bad;
  return mutate<unknown>(`/services/${serviceId}/tokens/${tokenId}`, "DELETE");
}

export async function deleteService(serviceId: number) {
  if (!Number.isInteger(serviceId)) return bad;
  return mutate<unknown>(`/services/${serviceId}`, "DELETE");
}

/** Asks OSV.dev again about every package of the service. */
export async function rescan(serviceId: number): Promise<Result<ScanResult>> {
  if (!Number.isInteger(serviceId)) return bad;
  return mutate<ScanResult>(`/ingest/scan/${serviceId}`, "POST");
}

/** One advisory with its full text, which is too long to send with the list. */
export async function readAdvisory(vulnId: number): Promise<Result<Advisory>> {
  if (!Number.isInteger(vulnId)) return bad;
  return run(() => api<Advisory>(`/vulnerabilities/${vulnId}`));
}

/** Opens a GitHub pull request that raises one package in one service. */
export async function openFixPr(serviceId: number, packageId: number): Promise<Result<FixPr>> {
  if (!Number.isInteger(serviceId) || !Number.isInteger(packageId)) return bad;
  return run(() => api<FixPr>("/remediation/fix-pr", { method: "POST", body: { service_id: serviceId, package_id: packageId } }));
}

export async function recomputeClusters(): Promise<Result<{ status: string }>> {
  return run(() => api<{ status: string }>("/clusters/recompute", { method: "POST" }));
}

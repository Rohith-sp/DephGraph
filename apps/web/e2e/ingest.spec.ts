import { expect, test } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";
import { apiData, apiPost, TOKEN } from "./api";
import { AUTH_DISABLED, EMAIL, SIGNOUT_EMAIL } from "./credentials";
import { addToAllTeams, reseed } from "./seed";

test.skip(!TOKEN, "needs DEV_API_TOKEN");
test.describe.configure({ mode: "serial" });

const SERVICE = 4;
const manifest = fs.readFileSync(path.resolve(__dirname, "../../api/tests/fixtures/requirements_flask.txt"), "utf8");
type Graph = { nodes: { name: string }[] };
type Page = { total: number };

let totalBefore = 0;
let totalAfter = 0;

test.beforeAll(async ({ request }) => {
  test.setTimeout(120_000); // the ingest queries the live OSV API
  totalBefore = (await apiData<Page>(request, "/vulnerabilities?page_size=1")).total;
  const res = await apiPost(request, "/ingest/manifest", {
    service_id: SERVICE,
    ecosystem: "pypi",
    filename: "requirements.txt",
    content: manifest,
  });
  // Advisories come from the live OSV API; without network the ingest itself fails.
  test.skip(res.status() >= 500, `ingest unavailable (${res.status()}), OSV or Mongo unreachable`);
  expect(res.status()).toBe(200);
  expect((await res.json()).data.packages_parsed).toBe(8);
  totalAfter = (await apiData<Page>(request, "/vulnerabilities?page_size=1")).total;
});

// The reseed drops every membership; the signed-in users (Supabase mode) must rejoin their teams.
test.afterAll(() => {
  reseed();
  if (!AUTH_DISABLED) for (const email of [EMAIL, SIGNOUT_EMAIL]) addToAllTeams(email);
});

test("ingested packages appear in the service graph", async ({ page, request }) => {
  const graph = await apiData<Graph>(request, `/services/${SERVICE}/graph`);
  expect(graph.nodes.map((n) => n.name)).toEqual(expect.arrayContaining(["flask", "werkzeug", "jinja2", "requests"]));
  await page.goto(`/services/${SERVICE}`);
  await expect(page.locator("[data-package]")).toHaveCount(graph.nodes.length);
  await expect(page.locator("[data-package]").filter({ hasText: "werkzeug" })).toBeVisible();
});

test("ingested advisories show up on /vulnerabilities", async ({ page }) => {
  expect(totalAfter).toBeGreaterThan(totalBefore);
  await page.goto("/vulnerabilities");
  await expect(page.getByRole("button", { name: `All ${totalAfter}`, exact: true })).toBeVisible();
});

import { expect, test } from "@playwright/test";
import { hydrated } from "./helpers";
import { apiData, TOKEN } from "./api";

type Graph = { nodes: { name: string; version: string; vuln_count: number; is_direct: boolean }[]; edges: unknown[] };

test.skip(!TOKEN, "needs DEV_API_TOKEN");

test("every package is in the tree and vulnerable ones are marked", async ({ page, request }) => {
  const graph = await apiData<Graph>(request, "/services/1/graph");
  await page.goto("/services/1");
  const packages = page.locator("[data-package]");
  await expect(packages).toHaveCount(graph.nodes.length);
  await expect(page.locator("[data-vulnerable]")).toHaveCount(graph.nodes.filter((n) => n.vuln_count > 0).length);
  await expect(packages.filter({ hasText: "aiohttp" })).not.toHaveAttribute("data-vulnerable");
  // one line into every package that came with another one
  await expect(page.getByRole("group", { name: "Dependency tree" }).locator("path")).toHaveCount(graph.nodes.filter((n) => !n.is_direct).length);
});

test("picking a package says how it got in", async ({ page }) => {
  await page.goto("/services/1");
  const pyyaml = await hydrated(page.getByRole("button", { name: /pyyaml ?4\.3\.9/ }));
  await pyyaml.click();
  await expect(pyyaml).toHaveAttribute("aria-pressed", "true");
  await expect(page.getByText(/^pyyaml 4\.3\.9 came in through .+\. .*known vulnerabilit.*Version 4\.9\.9 fixes/)).toBeVisible();
  await expect(page.getByRole("list", { name: "Paths to pyyaml" }).getByRole("listitem").first()).toContainText("api-gateway → ");
  await page.getByRole("button", { name: /flask ?3\.0\.8/ }).click();
  await expect(page.getByText(/^You installed flask 3\.0\.8\./)).toBeVisible();
});

test("the filters count what the API reports", async ({ page, request }) => {
  const { nodes } = await apiData<Graph>(request, "/services/1/graph");
  await page.goto("/services/1");
  const installed = nodes.filter((n) => n.is_direct).length;
  await (await hydrated(page.getByRole("button", { name: `${installed} you installed` }))).click();
  await expect(page.getByText(`You installed ${installed}. The other ${nodes.length - installed} came with them.`)).toBeVisible();
});

test("the service page lists licences and pull request checks", async ({ page }) => {
  await page.goto("/services/1");
  await expect(page.getByRole("region", { name: "Licences and upkeep" })).toContainText("GPL-3.0");
  await expect(page.getByRole("region", { name: "Pull request checks" })).toBeVisible();
});

test("removing a service asks first", async ({ page }) => {
  await page.goto("/services/1");
  await (await hydrated(page.getByRole("button", { name: "Remove service" }))).click();
  await expect(page.getByRole("alertdialog", { name: "Remove api-gateway" })).toBeVisible();
  await page.getByRole("button", { name: "Keep" }).click();
  await expect(page.getByRole("button", { name: "Remove service" })).toBeVisible();
});

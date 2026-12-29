import { expect, test } from "@playwright/test";
import { clickToUrl } from "./helpers";
import { apiData, TOKEN } from "./api";

test("home loads under 3s", async ({ page }) => {
  const start = Date.now();
  // "commit", not "load": the upgrade banner streams in behind a skeleton and holds `load` back
  await page.goto("/overview", { waitUntil: "commit" });
  await expect(page.getByRole("heading", { name: "Overview" })).toBeVisible();
  expect(Date.now() - start).toBeLessThan(3000);
});

test("dep graph renders nodes", async ({ page }) => {
  await page.goto("/services/1");
  await expect(page.locator("[data-package]").first()).toBeVisible();
});

test("vuln list shows critical badge", async ({ page }) => {
  await page.goto("/vulnerabilities");
  await expect(page.getByRole("list", { name: "Vulnerabilities" }).getByText("Critical", { exact: true }).first()).toBeVisible();
});

test.describe("overview figures match the API", () => {
  test.skip(!TOKEN, "needs DEV_API_TOKEN");

  test("stat cards, severity chart and exposure list", async ({ page, request }) => {
    const stats = await apiData<{ services: number; packages: number; open_vulns: number; critical_vulns: number }>(
      request,
      "/stats/overview",
    );
    await page.goto("/overview");
    for (const [label, value] of [
      ["Services", stats.services],
      ["Unique packages in production", stats.packages],
      ["Unique open vulnerabilities", stats.open_vulns],
      ["Unique critical vulnerabilities", stats.critical_vulns],
    ] as const) {
      const card = page.locator("dl dt").getByText(label, { exact: true }).locator("xpath=..");
      await expect(card).toContainText(value.toLocaleString("en-US"));
    }
    const bars = page.getByRole("region", { name: "Open vulnerabilities by severity" }).getByRole("listitem");
    await expect(bars.first()).toHaveText(`Critical${stats.critical_vulns}`);
    await expect(page.getByRole("link", { name: "api-gateway" })).toBeVisible();
  });
});

test("services list links to a service", async ({ page }) => {
  await page.goto("/services");
  await clickToUrl(page, page.getByRole("main").getByRole("link", { name: "api-gateway" }), /\/services\/1$/);
  await expect(page.getByRole("heading", { level: 1, name: "api-gateway" })).toBeVisible();
});

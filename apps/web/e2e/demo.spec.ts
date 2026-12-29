import { readFile } from "node:fs/promises";
import { expect, test } from "@playwright/test";
import { clickToUrl, hydrated } from "./helpers";

test.describe("public demo", () => {
  test.use({ storageState: { cookies: [], origins: [] } });

  // Against the server whose API is down: the demo must not need one.
  const DEMO = "http://localhost:3100";

  test("every page works without an API, and nothing can be changed", async ({ page }) => {
    const problems: string[] = [];
    page.on("pageerror", (e) => problems.push(String(e)));
    await page.goto(DEMO);
    await clickToUrl(page, page.getByRole("link", { name: "Try the demo" }), /\/overview$/);
    await expect(page.getByText("You are looking at read-only sample data")).toBeVisible();
    await expect(page.getByRole("img", { name: /^Open findings from/ })).toBeVisible();

    for (const [path, heading] of [
      ["/services", "Services"],
      ["/services/1", "api-gateway"],
      ["/vulnerabilities", "Vulnerabilities"],
      ["/remediation", "Remediation"],
      ["/remediation?team_id=2", "Remediation"],
      ["/clusters", "Clusters"],
      ["/settings", "Settings"],
    ]) {
      await page.goto(DEMO + path);
      await expect(page.getByRole("heading", { level: 1, name: heading })).toBeVisible();
      await expect(page.getByText("You are looking at read-only sample data")).toBeVisible();
    }
    await page.goto(`${DEMO}/remediation`);
    await (await hydrated(page.getByRole("button", { name: /^Open fix PR: werkzeug/ }))).click();
    await expect(page.getByText("The demo is read-only")).toBeVisible();
    expect(problems).toEqual([]);

    await page.getByRole("button", { name: "Leave demo" }).click();
    await expect(page).toHaveURL(`${DEMO}/`);
    expect((await page.context().cookies()).filter((c) => c.name === "demo")).toEqual([]);
  });

  test("with sign-in required, only the demo opens the pages, and leaving closes them", async ({ page }) => {
    const LIVE = "http://localhost:3300";
    await page.goto(`${LIVE}/overview`);
    await expect(page).toHaveURL(/\/login$/);

    await page.goto(LIVE);
    await clickToUrl(page, page.getByRole("link", { name: "Try the demo" }), /\/overview$/);
    await expect(page.getByText("You are looking at read-only sample data")).toBeVisible();
    const csv = await page.request.get(`${LIVE}/vulnerabilities/export`);
    expect(csv.headers()["content-type"]).toContain("text/csv");
    expect(await csv.text()).toContain("ID,Title,Severity");
    await page.goto(`${LIVE}/clusters`);
    await (await hydrated(page.getByRole("button", { name: "Group again now" }))).click();
    await expect(page.getByText("The demo is read-only")).toBeVisible();

    await page.getByRole("button", { name: "Leave demo" }).click();
    await expect(page).toHaveURL(`${LIVE}/`);
    await page.goto(`${LIVE}/overview`);
    await expect(page).toHaveURL(/\/login$/);
  });

  test("filters apply to the demo's CSV", async ({ page }) => {
    await page.goto(`${DEMO}/demo`);
    const all = await page.request.get(`${DEMO}/vulnerabilities/export`);
    const high = await page.request.get(`${DEMO}/vulnerabilities/export?severity=HIGH`);
    const rows = (await high.text()).trim().split("\r\n").slice(1);
    expect(rows.length).toBeGreaterThan(0);
    expect(rows.every((r) => r.includes(",High,"))).toBe(true);
    expect((await all.text()).trim().split("\r\n").length).toBeGreaterThan(rows.length + 1);
  });
});

test("the vulnerability list downloads as CSV with the current filter", async ({ page }) => {
  await page.goto("/vulnerabilities");
  await (await hydrated(page.getByRole("button", { name: /^Critical \d+$/ }))).click();
  const [file] = await Promise.all([page.waitForEvent("download"), page.getByRole("link", { name: "Download CSV" }).click()]);
  expect(file.suggestedFilename()).toBe("vulnerabilities.csv");
  const [header, ...rows] = (await readFile(await file.path(), "utf8")).trim().split("\r\n");
  expect(header).toContain("ID,Title,Severity");
  expect(rows.length).toBeGreaterThan(0);
  expect(rows.every((r) => r.includes(",Critical,"))).toBe(true);
});

test("a service downloads as a CycloneDX SBOM", async ({ page }) => {
  await page.goto("/services/1");
  const [file] = await Promise.all([page.waitForEvent("download"), page.getByRole("link", { name: "Download SBOM" }).click()]);
  const bom = JSON.parse(await readFile(await file.path(), "utf8"));
  expect(bom.bomFormat).toBe("CycloneDX");
  expect(bom.components.length).toBeGreaterThan(0);
  expect((await page.request.get("/services/999999/sbom")).status()).toBe(404);
});

test("the risk chart reads out a day from the keyboard", async ({ page }) => {
  await page.goto("http://localhost:3100/demo");
  const chart = await hydrated(page.getByRole("img", { name: /^Open findings from/ }));
  await chart.focus();
  const tip = chart.locator("xpath=..").getByRole("status");
  const last = await tip.textContent();
  await chart.press("ArrowLeft");
  await expect(tip).not.toHaveText(last!);
});

test("grouping and fix PRs say what is missing when GitHub is not set up", async ({ page }) => {
  await page.goto("/clusters");
  await (await hydrated(page.getByRole("button", { name: "Group again now" }))).click();
  await expect(page.getByText("Clustering runs as a scheduled job")).toBeVisible();
  await page.goto("/remediation");
  await (await hydrated(page.getByRole("button", { name: /^Open fix PR/ }).first())).click();
  await expect(page.getByText("The GitHub App is not configured")).toBeVisible();
});

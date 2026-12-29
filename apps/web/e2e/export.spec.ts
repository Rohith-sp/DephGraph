import { readFile } from "node:fs/promises";
import { expect, test } from "@playwright/test";
import { apiData, TOKEN } from "./api";
import { hydrated } from "./helpers";

test("the vulnerability CSV follows the severity filter", async ({ page, request }) => {
  test.skip(!TOKEN, "needs DEV_API_TOKEN");
  // One line per vulnerable package version, so vulnerabilities are counted by ID.
  const ids = async (path: string) => {
    const res = await page.request.get(path);
    expect(res.headers()["content-type"]).toContain("text/csv");
    const [header, ...rows] = (await res.text()).trim().split("\r\n");
    expect(header).toContain("ID,Title,Severity");
    return rows.map((r) => r.split(",")[0]);
  };
  const all = await ids("/vulnerabilities/export");
  const high = await ids("/vulnerabilities/export?severity=HIGH");
  const { total } = await apiData<{ total: number }>(request, "/vulnerabilities?severity=HIGH&page_size=1");
  expect(new Set(high).size).toBe(total);
  expect(high.length).toBeLessThanOrEqual(all.length);
});

test("Download CSV saves the filtered list as a file", async ({ page, request }) => {
  test.skip(!TOKEN, "needs DEV_API_TOKEN");
  const { total } = await apiData<{ total: number }>(request, "/vulnerabilities?severity=CRITICAL&page_size=1");
  await page.goto("/vulnerabilities");
  await (await hydrated(page.getByRole("button", { name: /^Critical \d+$/ }))).click();
  const link = page.getByRole("link", { name: "Download CSV" });
  await expect(link).toHaveAttribute("href", /severity=CRITICAL/);
  const [file] = await Promise.all([page.waitForEvent("download"), link.click()]);
  expect(file.suggestedFilename()).toBe("vulnerabilities.csv");
  const [header, ...rows] = (await readFile(await file.path(), "utf8")).trim().split("\r\n");
  expect(header).toContain("ID,Title,Severity");
  expect(new Set(rows.map((r) => r.split(",")[0])).size).toBe(total);
});

test("the risk chart reads out each day from the keyboard", async ({ page, request }) => {
  test.skip(!TOKEN, "needs DEV_API_TOKEN");
  const points = await apiData<{ day: string; open_findings: number }[]>(request, "/stats/history");
  expect(points.length).toBeGreaterThan(1);
  const label = (day: string) =>
    new Date(`${day}T00:00:00Z`).toLocaleDateString("en-GB", { day: "numeric", month: "short", timeZone: "UTC" });
  await page.goto("/overview");
  const chart = await hydrated(page.getByRole("img", { name: /^Open findings from/ }));
  await chart.focus();
  const tip = chart.locator("xpath=..").getByRole("status");
  const [previous, last] = points.slice(-2);
  await expect(tip).toContainText(label(last.day));
  await expect(tip).toContainText(`${last.open_findings} All`);
  await chart.press("ArrowLeft");
  await expect(tip).toContainText(label(previous.day));
  await expect(tip).toContainText(`${previous.open_findings} All`);
  await chart.press("ArrowRight");
  await expect(tip).toContainText(label(last.day));
});

test("a service downloads as a CycloneDX SBOM", async ({ page, request }) => {
  test.skip(!TOKEN, "needs DEV_API_TOKEN");
  const expected = await apiData<{ components: unknown[] }>(request, "/services/1/sbom");
  await page.goto("/services/1");
  const [file] = await Promise.all([page.waitForEvent("download"), page.getByRole("link", { name: "Download SBOM" }).click()]);
  const bom = JSON.parse(await readFile(await file.path(), "utf8"));
  expect(bom.bomFormat).toBe("CycloneDX");
  expect(bom.components.length).toBeGreaterThan(0);
  expect(bom.components).toHaveLength(expected.components.length);
  expect((await page.request.get("/services/999999/sbom")).status()).toBe(404);
});

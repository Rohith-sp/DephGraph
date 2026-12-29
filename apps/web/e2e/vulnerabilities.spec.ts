import { expect, test, type Page } from "@playwright/test";
import { hydrated } from "./helpers";

const rows = (page: Page) => page.getByRole("list", { name: "Vulnerabilities" }).getByRole("listitem");
const severity = (page: Page, name: string) => page.getByRole("group", { name: "Severity" }).getByRole("button", { name: new RegExp(`^${name} `) });
const search = (page: Page) => page.getByLabel("Search vulnerabilities");

test("a severity narrows the list and the URL", async ({ page }) => {
  await page.goto("/vulnerabilities");
  await (await hydrated(severity(page, "Critical"))).click();
  await expect(page).toHaveURL(/severity=CRITICAL/);
  await expect(rows(page)).toHaveCount(3);
  for (const row of await rows(page).all()) await expect(row).toContainText("Critical");
});

test("Back shows the filtered list the URL names", async ({ page }) => {
  await page.goto("/vulnerabilities");
  await (await hydrated(severity(page, "Critical"))).click();
  await expect(rows(page)).toHaveCount(3);
  await page.getByRole("link", { name: "Overview" }).click();
  await expect(page).toHaveURL(/\/overview$/);
  await page.goBack();
  await expect(severity(page, "Critical")).toHaveAttribute("aria-pressed", "true");
  await expect(rows(page)).toHaveCount(3);
});

test("search finds an advisory by id and by package", async ({ page }) => {
  await page.goto("/vulnerabilities");
  await (await hydrated(search(page))).fill("GHSA-seed-0003");
  await expect(rows(page)).toHaveCount(1);
  await expect(page.getByRole("complementary", { name: "Details" })).toContainText("GHSA-seed-0003");
  await expect(page).toHaveURL(/q=GHSA-seed-0003/);
  await search(page).fill("tokio");
  await expect(rows(page)).toHaveCount(1);
  await expect(rows(page).first()).toContainText("tokio");
});

test("the worst comes first and its details are open", async ({ page }) => {
  await page.goto("/vulnerabilities");
  await expect(rows(page).first()).toContainText("10.0");
  const details = page.getByRole("complementary", { name: "Details" });
  await expect(details).toContainText("Critical 10.0");
  const second = rows(page).nth(1).getByRole("button");
  await (await hydrated(second)).click();
  await expect(second).toHaveAttribute("aria-pressed", "true");
  await expect(details).toContainText("Critical 9.8");
  await expect(details.getByRole("link").first()).toHaveAttribute("href", /^\/services\/\d+$/);
});

test("filters survive a reload", async ({ page }) => {
  await page.goto("/vulnerabilities?severity=HIGH&service=3&q=seeded");
  const first = await rows(page).first().textContent();
  await page.reload();
  await expect(severity(page, "High")).toHaveAttribute("aria-pressed", "true");
  await expect(page.getByLabel("Service")).toHaveValue("3");
  await expect(search(page)).toHaveValue("seeded");
  await expect(rows(page).first()).toHaveText(first!);
});

test("on a phone the details open under the row", async ({ page }) => {
  await page.setViewportSize({ width: 400, height: 800 });
  await page.goto("/vulnerabilities");
  // The second row: the first one is tokio's, which the search below keeps.
  await (await hydrated(rows(page).nth(1).getByRole("button"))).click();
  await expect(rows(page).nth(1).getByText("Upgrade to")).toBeVisible();
  // A filter that hides the picked row must not expand another one.
  await search(page).fill("tokio");
  await expect(rows(page)).toHaveCount(1);
  await expect(rows(page).getByText("Upgrade to")).toHaveCount(0);
});

test("unknown filter values are ignored, not an error", async ({ page }) => {
  await page.goto("/vulnerabilities?severity=bogus&service=nope&page=-4");
  await expect(page.locator("main").getByRole("alert")).toHaveCount(0);
  await expect(rows(page).first()).toBeVisible();
});

test("a search with no match shows an empty state", async ({ page }) => {
  await page.goto("/vulnerabilities?q=zzzz-no-such-advisory");
  await expect(page.getByText("Nothing matches.")).toBeVisible();
});

test("order and package type narrow and reorder the list", async ({ page }) => {
  await page.goto("/vulnerabilities");
  await (await hydrated(page.getByLabel("Order"))).selectOption("mildest");
  await expect(rows(page).first()).toContainText("3.1"); // 2.4 (cargo) affects no production deployment: not listed
  await page.getByLabel("Ecosystem").selectOption("cargo");
  await expect(rows(page)).toHaveCount(1);
  await expect(page).toHaveURL(/ecosystem=cargo.*sort=cvss_score&order=asc/);
  await page.reload();
  await expect(page.getByLabel("Order")).toHaveValue("mildest");
  await expect(rows(page)).toHaveCount(1);
});

test("the advisory text opens on request", async ({ page }) => {
  await page.goto("/vulnerabilities");
  const details = page.getByRole("complementary", { name: "Details" });
  await (await hydrated(details.getByRole("button", { name: "Read the advisory" }))).click();
  await expect(details.getByRole("region", { name: "Advisory text" })).toBeVisible();
});

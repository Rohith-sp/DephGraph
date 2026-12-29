import { expect, test } from "@playwright/test";
import { hydrated } from "./helpers";
import { apiData, TOKEN } from "./api";

type Step = { package: string; new_coverage: number };

test.skip(!TOKEN, "needs DEV_API_TOKEN");

const upgrades = (page: import("@playwright/test").Page) => page.getByRole("list", { name: "Upgrades" }).getByRole("listitem");

test("picking a team shows its plan, each step adding to the last", async ({ page, request }) => {
  await page.goto("/remediation");
  await page.getByRole("navigation", { name: "Team" }).getByRole("link", { name: "Payments" }).click();
  await expect(page).toHaveURL(/team_id=2/);
  const steps = await apiData<Step[]>(request, "/remediation/plan/2");
  await expect(upgrades(page)).toHaveCount(steps.length);
  let fixed = 0;
  for (const [i, s] of steps.entries()) {
    fixed += s.new_coverage;
    await expect(upgrades(page).nth(i)).toContainText(`Upgrade ${s.package}`);
    await expect(upgrades(page).nth(i)).toContainText(new RegExp(`${fixed} of \\d+ (after this step|fixed)`));
  }
});

test("save the plan, tick an upgrade off, and find it again after a reload", async ({ page, request }) => {
  const steps = await apiData<Step[]>(request, "/remediation/plan/1");
  await page.goto("/remediation");
  await (await hydrated(page.getByRole("button", { name: /^Save/ }))).click();
  await expect(page.getByText("Plan saved")).toBeVisible();
  await expect(page.getByText(`0 of ${steps.length} upgrades done`)).toBeVisible();

  const name = `upgrade ${steps[0].package}`;
  await page.getByRole("button", { name: `Mark done: ${name}` }).click();
  await expect(page.getByText(`1 of ${steps.length} upgrades done`)).toBeVisible();

  await page.reload();
  await expect(page.getByText(`1 of ${steps.length} upgrades done`)).toBeVisible();
  await (await hydrated(page.getByRole("button", { name: `Undo: ${name}` }))).click();
  await expect(page.getByText(`0 of ${steps.length} upgrades done`)).toBeVisible();
});

// The e2e environment has no GitHub App on purpose.
test("an admin asking for a fix PR is told the GitHub App is not configured", async ({ page }) => {
  await page.goto("/remediation");
  await (await hydrated(page.getByRole("button", { name: /^Open fix PR/ }).first())).click();
  await expect(page.getByText("The GitHub App is not configured")).toBeVisible();
});

test("an invalid team id falls back to the first team", async ({ page }) => {
  await page.goto("/remediation?team_id=1.5");
  await expect(page.locator("main").getByRole("alert")).toHaveCount(0);
  await expect(page.getByRole("navigation", { name: "Team" }).getByRole("link").first()).toHaveAttribute("aria-current", "true");
  await expect(upgrades(page).first()).toBeVisible();
});

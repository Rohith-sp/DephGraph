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
  await expect(upgrades(page)).toHaveCount(Math.min(steps.length, 10));
  if (steps.length > 10) {
    await (await hydrated(page.getByRole("button", { name: `Show all ${steps.length}` }))).click();
    await expect(upgrades(page)).toHaveCount(steps.length);
  }
  let fixed = 0;
  for (const [i, s] of steps.entries()) {
    fixed += s.new_coverage;
    await expect(upgrades(page).nth(i)).toContainText(`Upgrade ${s.package}`);
    await expect(upgrades(page).nth(i)).toContainText(new RegExp(`${fixed} of \\d+ cleared`));
  }
});

test("choosing a service shows only its upgrades, and Back shows all again", async ({ page, request }) => {
  type Target = { service_id: number; name: string };
  const all = await apiData<(Step & { targets: Target[] })[]>(request, "/remediation/plan/1");
  const service = all[0].targets[0];
  const own = await apiData<Step[]>(request, `/remediation/plan/1?service_id=${service.service_id}`);
  expect(own.length).toBeLessThan(all.length);

  await page.goto("/remediation?team_id=1");
  const filter = await hydrated(page.getByRole("combobox", { name: "Service" }));
  await filter.selectOption({ label: service.name });
  await expect(page).toHaveURL(new RegExp(`service=${service.service_id}`));
  await expect(upgrades(page)).toHaveCount(Math.min(own.length, 10));
  await expect(upgrades(page).first()).toContainText(`in ${service.name}`);
  await expect(page.getByRole("button", { name: /^Save plan|^Start a new plan/ })).toHaveCount(0);

  await page.goBack();
  await expect(filter).toHaveValue("");
  await expect(upgrades(page)).toHaveCount(Math.min(all.length, 10));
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

test("fix all lists what it will change before anything is sent", async ({ page }) => {
  await page.goto("/remediation");
  const all = page.getByRole("button", { name: /^Fix all in / });
  test.skip((await all.count()) === 0, "no seeded service has two fixable direct packages");
  await (await hydrated(all.first())).click();
  const confirm = page.getByRole("group", { name: /^Confirm: fix all in / });
  expect(await confirm.getByRole("listitem").count()).toBeGreaterThan(1);
  await confirm.getByRole("button", { name: "Open pull request" }).click();
  await expect(page.getByText("The GitHub App is not configured")).toBeVisible();
});

test("an invalid team id falls back to the first team", async ({ page }) => {
  await page.goto("/remediation?team_id=1.5");
  await expect(page.locator("main").getByRole("alert")).toHaveCount(0);
  await expect(page.getByRole("navigation", { name: "Team" }).getByRole("link").first()).toHaveAttribute("aria-current", "true");
  await expect(upgrades(page).first()).toBeVisible();
});

import { expect, test } from "@playwright/test";
import { hydrated } from "./helpers";

test("create a team, then add a service to it", async ({ page }) => {
  await page.goto("/settings");
  await (await hydrated(page.getByLabel("Team name"))).fill("Onboarding Squad");
  await page.getByRole("button", { name: "Create team" }).click();
  await page.getByRole("navigation", { name: "Team" }).getByRole("link", { name: "Onboarding Squad" }).click();
  await expect(page.getByRole("heading", { name: "Onboarding Squad team" })).toBeVisible();

  // A saved alert setting is still shown after leaving and going Back.
  const alert = await hydrated(page.getByRole("checkbox", { name: /^Open an issue/ }));
  const before = await alert.isChecked();
  await alert.click();
  await expect(page.getByText("Alert settings saved")).toBeVisible();
  await page.getByRole("link", { name: "Overview" }).click();
  await expect(page).toHaveURL(/\/overview$/);
  await page.goBack();
  await expect(alert).toBeChecked({ checked: !before });

  await page.goto("/services");
  // The repository panel is not rendered (and GitHub not asked) until it is opened.
  await expect(page.getByRole("heading", { name: "Add a service" })).toHaveCount(0);
  await (await hydrated(page.getByRole("link", { name: "Add service" }))).click();
  await (await hydrated(page.getByLabel("GitHub repository URL"))).fill("https://github.com/Acme/Onboarding-Demo.git");
  await page.locator("select[name=team]").selectOption({ label: "Onboarding Squad" });
  await page.getByRole("button", { name: "Add service" }).click();
  await expect(page.getByRole("link", { name: "onboarding-demo" })).toBeVisible();
});

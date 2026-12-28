import { expect, test } from "@playwright/test";

test.describe("signed out", () => {
  test.use({ storageState: { cookies: [], origins: [] } }); // a signed-in user is sent to /overview
  test("landing page explains the product and leads to sign-in", async ({ page }) => {
    await page.goto("/");
    await expect(page.getByRole("heading", { level: 1 })).toHaveText("Find the risk you didn’t install");
    await page.getByRole("link", { name: "Scan a project" }).first().click();
    await expect(page).toHaveURL(/\/login$/);
    await expect(page.getByRole("button", { name: "Continue with GitHub" })).toBeVisible();
    await page.getByRole("link", { name: "Forgot password?" }).click();
    await expect(page.getByRole("button", { name: "Email me a reset link" })).toBeVisible();
  });
});

test("a vulnerability opens its details and closes again", async ({ page }) => {
  await page.goto("/vulnerabilities");
  const title = page.getByRole("table").getByRole("link").nth(2); // after the two sortable headers
  const name = (await title.textContent())!.trim();
  await title.click();
  const panel = page.getByRole("complementary", { name });
  await expect(panel.getByRole("heading", { name: "Affected packages" })).toBeVisible();
  await panel.getByRole("link", { name: "Close details" }).click();
  await expect(panel).toHaveCount(0);
});

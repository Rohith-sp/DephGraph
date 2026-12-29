import { expect, test } from "@playwright/test";
import { hydrated } from "./helpers";

test.describe("signed out", () => {
  test.use({ storageState: { cookies: [], origins: [] } }); // a signed-in user is sent to /overview
  test("landing page explains the product and leads to sign-in", async ({ page }) => {
    await page.goto("/");
    await expect(page.getByRole("heading", { level: 1 })).toHaveText("Find the risk you didn’t install");
    await page.getByRole("link", { name: "Add a repository" }).first().click();
    await expect(page).toHaveURL(/\/login$/);
    await expect(page.getByRole("button", { name: "Continue with GitHub" })).toBeVisible();
    await page.getByRole("link", { name: "Forgot password?" }).click();
    await expect(page.getByRole("button", { name: "Email me a reset link" })).toBeVisible();
  });
});

test("Dex lifts a package when pressed and says something", async ({ page }) => {
  await page.goto("/overview");
  const dex = await hydrated(page.getByRole("button", { name: /^Dex/ }));
  await dex.click();
  await expect(dex.locator("svg")).toHaveAttribute("data-lifted", "true");
  await expect(dex.locator("xpath=..").getByRole("status")).not.toBeEmpty();
});

test("the browser tab shows Dex", async ({ page, request }) => {
  await page.goto("/overview");
  const href = await page.locator('link[rel="icon"][type="image/svg+xml"]').first().getAttribute("href");
  const icon = await request.get(href!, { maxRedirects: 0 });
  expect(icon.status()).toBe(200);
  expect(icon.headers()["content-type"]).toContain("image/svg+xml");
  // older browsers and crawlers ask for /favicon.ico directly
  expect((await request.get("/favicon.ico", { maxRedirects: 0 })).status()).toBe(200);
});

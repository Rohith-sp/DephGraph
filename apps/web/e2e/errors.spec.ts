import { expect, test } from "@playwright/test";
import { clickToUrl, hydrated } from "./helpers";
import { AUTH_DISABLED } from "./credentials";

test("an unknown service id is a 404 page, not a crash", async ({ page }) => {
  await page.goto("/services/999999");
  await expect(page.getByRole("heading", { name: "Not found" })).toBeVisible();
  await clickToUrl(page, page.getByRole("link", { name: "Back to services" }), /\/services$/);
});

test("a non-numeric service id is a 404 page", async ({ page }) => {
  await page.goto("/services/abc");
  await expect(page.getByRole("heading", { name: "Not found" })).toBeVisible();
});

// "/" is the landing page signed out; signed in, middleware sends it on to /overview.
test("an address that matches no page leads back home", async ({ page }) => {
  await page.goto("/no-such-page");
  await expect(page.getByRole("heading", { name: "Page not found" })).toBeVisible();
  await clickToUrl(page, page.getByRole("link", { name: "Back to home" }), AUTH_DISABLED ? /\/$/ : /\/overview$/);
});

// Signed out: with a session, middleware sends the sign-in pages to /overview.
test.describe("signed out", () => {
  test.use({ storageState: { cookies: [], origins: [] } });

  for (const [path, name, to] of [
    ["/login", "Back to home", /\/$/],
    ["/register", "Back to home", /\/$/],
    ["/forgot-password", "Back to sign in", /\/login$/],
  ] as const)
    test(`${path} has a way back`, async ({ page }) => {
      await page.goto(path);
      await clickToUrl(page, page.getByRole("link", { name }), to);
    });
});

test("/reset-password has a way back", async ({ page }) => {
  await page.goto("/reset-password");
  await clickToUrl(page, page.getByRole("link", { name: "Back to overview" }), /\/overview$/);
});

test.describe("API down", () => {
  test.skip(!AUTH_DISABLED, "second server runs without auth only in AUTH_DISABLED mode");

  // Port 3100 is the same build with API_URL pointing at a closed port (see playwright.config.ts).
  test("error boundary offers a retry that tries again", async ({ page }) => {
    await page.goto("http://localhost:3100/services");
    const alert = page.locator("main").getByRole("alert");
    await expect(alert).toContainText("Could not load this page");
    const requests: string[] = [];
    page.on("request", (r) => requests.push(r.url()));
    await (await hydrated(alert.getByRole("button", { name: "Try again" }))).click();
    await expect.poll(() => requests.length).toBeGreaterThan(0);
    await expect(alert).toBeVisible();
  });
});

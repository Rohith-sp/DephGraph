import { expect, test } from "@playwright/test";

// Next 15.5 shipped a React build that could leave a refresh pending forever: the server had finished, the page
// never changed. It was random, so each page is refreshed several times.
for (const path of ["/services?add", "/services/1", "/vulnerabilities"])
  test(`${path} shows new data after every refresh`, async ({ page }) => {
    for (let i = 0; i < 4; i++) {
      await page.goto(path);
      const link = page.getByRole("link", { name: "Overview" });
      await expect(link).toBeVisible();
      await page.evaluate(() => (window as unknown as { next: { router: { refresh(): void } } }).next.router.refresh());
      // A navigation waits for the refresh before it, so it only lands when the refresh did.
      await link.click();
      await expect(page).toHaveURL(/\/overview$/, { timeout: 5000 });
      await expect(page.getByRole("heading", { level: 1, name: "Overview" })).toBeVisible();
    }
  });

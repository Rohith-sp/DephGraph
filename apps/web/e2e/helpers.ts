import { expect, type Locator, type Page } from "@playwright/test";

// React tags a DOM node with __reactProps$… once it is hydrated. Next's router drops a click that
// lands earlier, so interact only after this resolves.
export async function hydrated(target: Locator): Promise<Locator> {
  await target.waitFor();
  await expect.poll(() => target.evaluate((el) => Object.keys(el).some((k) => k.startsWith("__reactProps")))).toBe(true);
  return target;
}

// One click must be enough: retrying here once hid a bug where users' clicks did nothing.
export async function clickToUrl(page: Page, target: Locator, url: RegExp) {
  await (await hydrated(target)).click();
  await expect(page).toHaveURL(url);
}

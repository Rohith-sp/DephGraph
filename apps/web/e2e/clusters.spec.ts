import { expect, test } from "@playwright/test";
import { hydrated } from "./helpers";
import { apiData, TOKEN } from "./api";

type Cluster = { label: string; member_count: number; embeddings_available: boolean; members: { x: number | null; y: number | null }[] };

test.skip(!TOKEN, "needs DEV_API_TOKEN");

test("every group can be picked; the map shows when coordinates exist", async ({ page, request }) => {
  const clusters = await apiData<Cluster[]>(request, "/clusters");
  await page.goto("/clusters");
  const groups = page.getByRole("group", { name: "Groups" }).getByRole("button");
  await expect(groups).toHaveCount(clusters.length);
  for (const [i, c] of clusters.entries()) {
    await (await hydrated(groups.nth(i))).click();
    await expect(page.getByRole("heading", { level: 2 })).toContainText(`${c.member_count} packages`);
  }
  if (clusters.some((c) => c.members.some((m) => m.x != null))) {
    await expect(page.getByRole("img", { name: "Map of packages grouped by what they do" })).toBeVisible();
  } else if (clusters.some((c) => !c.embeddings_available)) {
    await expect(page.getByText("The map is unavailable")).toBeVisible();
  } else {
    await expect(page.getByRole("img", { name: "Map of packages grouped by what they do" })).toHaveCount(0);
  }
});

test("services that carry several packages of a group are listed", async ({ page }) => {
  await page.goto("/clusters");
  await expect(page.getByRole("list", { name: "Services using two or more of these" }).getByRole("listitem").first()).toContainText(", ");
});

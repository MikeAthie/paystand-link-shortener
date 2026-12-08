import { createServer } from "node:http";
import { expect, test, type Page } from "@playwright/test";

const destinationField = (page: Page) => page.getByRole("textbox", { name: "Destination URL" });
const linkRows = (page: Page) => page.getByRole("list", { name: "Saved links" }).getByRole("listitem");
const renameField = (page: Page) => page.getByRole("textbox", { name: "New short link" });
const save = (page: Page) => page.getByRole("button", { name: "Save changes" });

async function createShortLink(page: Page, destination: string, name: string) {
  await destinationField(page).fill(destination);
  await page.getByRole("textbox", { name: /Custom short link/ }).fill(name);
  await expect(page.getByText("Available", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Shorten link" }).click();
  await expect(page.getByText("Short link created", { exact: true })).toBeVisible();
}

async function editLink(page: Page, destination: string) {
  await page.goto("/");
  await destinationField(page).fill(destination);
  await page.getByRole("button", { name: "Change short link" }).click();
  await expect(renameField(page)).toBeFocused();
}

const landing = createServer((_request, response) => {
  response.setHeader("Content-Type", "text/html; charset=utf-8");
  response.end("<!doctype html><title>Test destination</title><h1>Test destination reached</h1>");
});
let landingOrigin: string;

test.beforeAll(async () => {
  await new Promise<void>((resolve, reject) => {
    landing.once("error", reject);
    landing.listen(0, "127.0.0.1", resolve);
  });
  const address = landing.address();
  if (!address || typeof address === "string") throw new Error("Test destination did not bind to TCP.");
  landingOrigin = "http://127.0.0.1:" + address.port;
});

test.afterAll(async () => {
  await new Promise<void>((resolve, reject) => landing.close(error => error ? reject(error) : resolve()));
});

test("mobile create, real redirects, rename, three clicks, invalid input, and 404", async ({ page, baseURL }) => {
  const destination = landingOrigin + "/events?session=1#agenda";
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Your links" })).toBeVisible();
  await destinationField(page).fill("ftp://example.org/file");
  await destinationField(page).press("Enter");
  await expect(page.getByRole("alert")).toContainText(/https?:\/\//i);
  await expect(destinationField(page)).toBeFocused();

  await createShortLink(page, destination, "spring-demo");
  const row = linkRows(page).filter({ hasText: destination });
  await expect(row.getByText("0", { exact: true })).toBeVisible();
  await row.getByRole("link", { name: baseURL + "/spring-demo", exact: true }).click();
  await expect(page).toHaveURL(destination);
  await expect(page.getByRole("heading", { name: "Test destination reached" })).toBeVisible();
  await page.goBack();
  await expect(row.getByText("1", { exact: true })).toBeVisible();

  await editLink(page, destination);
  await renameField(page).fill("summer-demo");
  await save(page).click();
  await expect(row.getByRole("link", { name: baseURL + "/summer-demo", exact: true })).toBeVisible();

  for (const code of ["spring-demo", "summer-demo"]) {
    const redirected = await page.goto("/" + code);
    expect(redirected?.request().redirectedFrom()?.url()).toBe(baseURL + "/" + code);
    await expect(page).toHaveURL(destination);
  }

  await page.goto("/");
  await expect(linkRows(page)).toHaveCount(1);
  await expect(row.getByText("3", { exact: true })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(360);
  const missing = await page.goto("/unknown-demo");
  expect(missing?.status()).toBe(404);
  await expect(page.getByRole("heading", { name: "Short link not found" })).toBeVisible();
});

test("two real tabs leave a stale rename draft open for review", async ({ page, context }) => {
  const destination = landingOrigin + "/two-tabs";
  await page.goto("/");
  await createShortLink(page, destination, "tab-start");
  await editLink(page, destination);
  await renameField(page).fill("tab-draft");

  const other = await context.newPage();
  await editLink(other, destination);
  await renameField(other).fill("tab-winner");
  await save(other).click();
  await expect(linkRows(other).filter({ hasText: destination })).toContainText("/tab-winner");

  await page.bringToFront();
  await save(page).click();
  await expect(page.getByRole("alert")).toContainText(/changed|review/i);
  await expect(renameField(page)).toHaveValue("tab-draft");
  await expect(save(page)).toBeDisabled();
  await expect(page.getByRole("button", { name: "Review latest link" })).toBeVisible();
  await expect(linkRows(page).filter({ hasText: destination })).toContainText("/tab-winner");
});

import { expect, type Page, type Route } from "@playwright/test";
import { holdResponse, releaseLateRead, respond, test, type Link } from "./http-fixture.js";

const links = "/api/links";
const lookup = "/api/links/lookup";
const availability = "/api/codes/availability";

const existing: Link = {
  id: 12,
  destination_url: "https://example.org/events?source=demo&source=invite#schedule",
  code: "spring-demo",
  clicks: 3,
  revision: 31,
};

const destination = (page: Page) => page.getByRole("textbox", { name: "Destination URL", exact: true });
const optionalName = (page: Page) => page.getByRole("textbox", { name: /Custom short link/ });
const newName = (page: Page) => page.getByRole("textbox", { name: "New short link", exact: true });
const createButton = (page: Page) => page.getByRole("button", { name: "Shorten link", exact: true });
const changeButton = (page: Page) => page.getByRole("button", { name: "Change short link", exact: true });
const saveButton = (page: Page) => page.getByRole("button", { name: "Save changes", exact: true });

function shortLink(page: Page, code: string) {
  const path = `/${code}`;
  const absolute = new URL(path, page.url()).href;
  return page.getByRole("link").and(page.locator(`[href="${path}"], [href="${absolute}"]`));
}

function openAction(page: Page, code: string) {
  return shortLink(page, code).and(page.getByRole("link", { name: /^Open\b/i }));
}

function available(route: Route) {
  const code = new URL(route.request().url()).searchParams.get("code");
  return respond(route, { code, available: true });
}

async function editExisting(page: Page, link: Link) {
  await destination(page).fill(link.destination_url);
  await expect(changeButton(page)).toBeVisible();
  await changeButton(page).click();
  await expect(newName(page)).toBeFocused();
}

async function restoreFromHistory(page: Page) {
  // Emulate restoration without depending on headless Chromium retaining the page.
  await page.evaluate(() => window.dispatchEvent(new PageTransitionEvent("pageshow", {
    persisted: true,
  })));
}

for (const outcome of [
  { description: "creates a link (201)", status: 201, created: true, code: "K8x_vT2q" },
  { description: "reuses a link (200)", status: 200, created: false, code: existing.code },
]) {
  test(`Enter during a pending destination lookup ${outcome.description}`, async ({ api, page }) => {
    const pendingLookup = holdResponse();
    const pendingCreate = holdResponse();
    const confirmed = {
      ...existing,
      code: outcome.code,
      clicks: outcome.created ? 0 : existing.clicks,
    };
    let stored: Link[] = [];
    api.handle("GET", links, (route) => respond(route, { links: stored }));
    api.handle("POST", lookup, pendingLookup.hold);
    api.handle("POST", links, pendingCreate.hold);

    await page.goto("/");
    await destination(page).fill(existing.destination_url);
    expect((await pendingLookup.request).postDataJSON()).toEqual({
      destination_url: existing.destination_url,
    });
    await expect(optionalName(page)).toBeHidden();

    await destination(page).press("Enter");
    expect((await pendingCreate.request).postDataJSON()).toEqual({
      destination_url: existing.destination_url,
    });
    await page.keyboard.press("Enter");
    await expect(optionalName(page)).toBeHidden();

    await expect(openAction(page, confirmed.code)).toBeHidden();
    stored = [confirmed];
    await pendingCreate.release({ link: confirmed, created: outcome.created }, outcome.status);
    await expect(openAction(page, confirmed.code)).toBeVisible();

    // This lookup read an empty snapshot before the create/reuse was committed.
    await releaseLateRead(page, pendingLookup, { link: null });
    await expect(openAction(page, confirmed.code)).toBeVisible();
    await expect(optionalName(page)).toBeHidden();
    if (!outcome.created) {
      await expect(page.getByText("This destination already has a short link")).toBeVisible();
      await expect(changeButton(page)).toBeVisible();
    }
    expect(api.requests("POST", links)).toHaveLength(1);
  });
}

test("shows the optional name after lookup and keeps it after a write-time conflict", async ({ api, page }) => {
  const pendingLookup = holdResponse();
  const olderAvailability = holdResponse();
  const claimed = "spring-demo";
  const saved = { ...existing, code: "summer-demo", clicks: 0, revision: 47 };
  let stored: Link[] = [];
  api.handle("GET", links, (route) => respond(route, { links: stored }));
  api.handle("POST", lookup, pendingLookup.hold);
  api.handle("GET", availability, (route) => {
    const code = new URL(route.request().url()).searchParams.get("code");
    if (code === "old-name") return olderAvailability.hold(route);
    return available(route);
  });
  api.handle("POST", links, (route) => {
    if (route.request().postDataJSON().custom_code === claimed) {
      return respond(route, {
        error: {
          code: "code_taken",
          message: "That name was just taken. Choose another.",
          field: "custom_code",
        },
      }, 409);
    }
    stored = [saved];
    return respond(route, { link: saved, created: true }, 201);
  });

  await page.goto("/");
  await destination(page).fill(existing.destination_url);
  await pendingLookup.request;
  await expect(optionalName(page)).toBeHidden();
  await pendingLookup.release({ link: null });
  await expect(optionalName(page)).toBeVisible();

  await optionalName(page).fill("old-name");
  await olderAvailability.request;
  await optionalName(page).fill(claimed);
  await expect(page.getByText("Available", { exact: true })).toBeVisible();
  await releaseLateRead(page, olderAvailability, { code: "old-name", available: false });
  await expect(page.getByText("Available", { exact: true })).toBeVisible();

  await createButton(page).click();
  await expect(page.getByText(/name.*(?:taken|in use|claimed)/i)).toBeVisible();
  await expect(optionalName(page)).toHaveValue(claimed);
  await expect(destination(page)).toHaveValue(existing.destination_url);
  await expect(openAction(page, claimed)).toBeHidden();

  await optionalName(page).fill(saved.code);
  await createButton(page).click();
  await expect(openAction(page, saved.code)).toBeVisible();
  expect(api.requests("POST", links).map((request) => request.postDataJSON())).toEqual([
    { destination_url: existing.destination_url, custom_code: claimed },
    { destination_url: existing.destination_url, custom_code: saved.code },
  ]);
});

for (const availabilityState of ["pending", "unavailable"] as const) {
  test(`saves a valid rename while name availability is ${availabilityState}`, async ({ api, page }) => {
    const pendingAvailability = holdResponse();
    const saved = { ...existing, code: "summer-demo", revision: 47 };
    let stored = existing;
    api.handle("GET", links, (route) => respond(route, { links: [stored] }));
    api.handle("POST", lookup, (route) => respond(route, { link: stored }));
    api.handle("GET", availability, pendingAvailability.hold);
    api.handle("PATCH", `${links}/${existing.id}`, (route) => {
      stored = saved;
      return respond(route, { link: saved });
    });

    await page.goto("/");
    await editExisting(page, existing);
    await newName(page).fill(saved.code);
    expect(new URL((await pendingAvailability.request).url()).searchParams.get("code")).toBe(saved.code);

    if (availabilityState === "unavailable") {
      await pendingAvailability.release({
        error: { code: "storage_unavailable", message: "Try again shortly." },
      }, 503);
      await expect(page.getByText("Availability unknown", { exact: true })).toBeVisible();
    } else {
      await expect(page.getByText(/Checking availability/)).toBeVisible();
    }

    await saveButton(page).click();
    await expect(openAction(page, saved.code)).toBeVisible();
    expect(api.requests("PATCH", `${links}/${existing.id}`).map((request) => request.postDataJSON()))
      .toEqual([{ custom_code: saved.code, expected_revision: existing.revision }]);

    if (availabilityState === "pending") {
      await releaseLateRead(page, pendingAvailability, { code: saved.code, available: false });
      await expect(openAction(page, saved.code)).toBeVisible();
      await expect(newName(page)).toBeHidden();
    }
  });
}

test("keeps a stale two-tab rename draft and its captured revision across list refreshes", async ({ api, context, page }) => {
  const otherTab = await context.newPage();
  const olderList = holdResponse();
  const newCurrent = { ...existing, code: "summer-demo", revision: 47 };
  const patchPath = `${links}/${existing.id}`;
  const draft = "autumn-demo";
  let stored = existing;
  let holdNextList = false;
  api.handle("GET", links, (route) => {
    if (holdNextList && route.request().frame().page() === page) {
      holdNextList = false;
      return olderList.hold(route);
    }
    return respond(route, { links: [stored] });
  });
  api.handle("POST", lookup, (route) => respond(route, { link: stored }));
  api.handle("GET", availability, available);
  api.handle("PATCH", patchPath, (route) => {
    const body = route.request().postDataJSON();
    if (body.expected_revision !== stored.revision) {
      return respond(route, {
        error: { code: "stale_revision", message: "This link changed. Review the latest short link." },
        link: stored,
      }, 409);
    }

    stored = { ...newCurrent, code: body.custom_code, revision: stored.revision + 16 };
    return respond(route, { link: stored });
  });

  await Promise.all([page.goto("/"), otherTab.goto("/")]);
  await expect(openAction(page, existing.code)).toBeVisible();
  await expect(openAction(otherTab, existing.code)).toBeVisible();
  await editExisting(otherTab, existing);
  await newName(otherTab).fill(draft);
  await expect(otherTab.getByText("Available", { exact: true })).toBeVisible();

  await editExisting(page, existing);
  await newName(page).fill(newCurrent.code);
  await expect(page.getByText("Available", { exact: true })).toBeVisible();
  holdNextList = true;
  await restoreFromHistory(page);
  await olderList.request;
  await expect(openAction(page, existing.code)).toBeVisible();
  await expect(newName(page)).toHaveValue(newCurrent.code);
  await saveButton(page).click();
  await expect(openAction(page, newCurrent.code)).toBeVisible();

  await releaseLateRead(page, olderList, { links: [existing] });
  await expect(openAction(page, existing.code)).toBeHidden();
  await expect(openAction(page, newCurrent.code)).toBeVisible();

  await restoreFromHistory(otherTab);
  await expect(openAction(otherTab, newCurrent.code)).toBeVisible();
  await expect(newName(otherTab)).toHaveValue(draft);
  await saveButton(otherTab).click();
  await expect(otherTab.getByRole("alert").filter({
    hasText: /review.*(?:latest|current)|(?:latest|current).*review/i,
  })).toBeVisible();
  await expect(otherTab.getByRole("button", { name: /Review latest/i })).toBeVisible();
  await expect(saveButton(otherTab)).toBeDisabled();
  await expect(newName(otherTab)).toHaveValue(draft);
  await expect(openAction(otherTab, newCurrent.code)).toBeVisible();
  expect(api.requests("PATCH", patchPath).map((request) => request.postDataJSON())).toEqual([
    { custom_code: newCurrent.code, expected_revision: existing.revision },
    { custom_code: draft, expected_revision: existing.revision },
  ]);
});

test("a late create updates the list and leaves the active rename editor intact", async ({ api, page }) => {
  const pendingCreate = holdResponse();
  const created: Link = {
    id: 13,
    destination_url: "https://example.org/other-work",
    code: "Jx3_fRq2",
    clicks: 0,
    revision: 48,
  };
  const draft = "autumn-demo";
  let stored = [existing];
  api.handle("GET", links, (route) => respond(route, { links: stored }));
  api.handle("POST", lookup, (route) => {
    const body = route.request().postDataJSON();
    const link = stored.find((candidate) => candidate.destination_url === body.destination_url) ?? null;
    return respond(route, { link });
  });
  api.handle("POST", links, pendingCreate.hold);
  api.handle("GET", availability, available);

  await page.goto("/");
  await destination(page).fill(created.destination_url);
  await destination(page).press("Enter");
  expect((await pendingCreate.request).postDataJSON()).toEqual({ destination_url: created.destination_url });

  await editExisting(page, existing);
  await newName(page).fill(draft);
  await expect(page.getByText("Available", { exact: true })).toBeVisible();
  stored = [created, existing];
  await pendingCreate.release({ link: created, created: true }, 201);

  await expect(openAction(page, created.code)).toBeVisible();
  await expect(destination(page)).toHaveValue(existing.destination_url);
  await expect(newName(page)).toHaveValue(draft);
  await expect(newName(page)).toBeFocused();
});

test("opens the short URL and refreshes the displayed count on return", async ({ api, page, context }) => {
  const link = { ...existing, clicks: 0 };
  let visits = 0;
  api.handle("GET", links, (route) => respond(route, { links: [{ ...link, clicks: visits }] }));
  await context.route(`**/${link.code}`, (route) => {
    expect(route.request().isNavigationRequest()).toBe(true);
    visits += 1;
    return route.fulfill({
      contentType: "text/html",
      headers: { "cache-control": "no-store" },
      body: "<!doctype html><title>Opened short link</title><h1>Opened short link</h1>",
    });
  });

  await page.goto("/");
  await expect(page.getByText(/^(?:0|0 clicks)$/)).toBeVisible();
  expect(visits).toBe(0);
  const shortURL = new URL(`/${link.code}`, page.url()).href;
  const sameTabLink = shortLink(page, link.code).and(page.locator(":not([target='_blank'])"));
  await sameTabLink.click();
  await expect(page).toHaveURL(shortURL);
  await expect(page.getByRole("heading", { name: "Opened short link" })).toBeVisible();

  const refreshed = page.waitForResponse((response) =>
    response.request().method() === "GET" && new URL(response.url()).pathname === links,
  );
  await page.goBack();
  await refreshed;
  await expect(page.getByRole("heading", { name: "Your links" })).toBeVisible();
  await expect(page.getByText(/^(?:1|1 clicks?)$/)).toBeVisible();
  expect(visits).toBe(1);
});

test("supports keyboard validation and rename focus on a 360 px viewport", async ({ api, page }) => {
  const mobileLink: Link = {
    ...existing,
    destination_url: `https://example.org/docs/${"long-path-segment-".repeat(8)}installation`,
  };
  await page.setViewportSize({ width: 360, height: 800 });
  api.handle("GET", links, (route) => respond(route, { links: [mobileLink] }));
  api.handle("POST", lookup, (route) => respond(route, { link: mobileLink }));

  await page.goto("/");
  await destination(page).focus();
  await page.keyboard.type("not a URL");
  await page.keyboard.press("Tab");
  await expect(createButton(page)).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(destination(page)).toBeFocused();
  await expect(page.getByText(/(?:valid|invalid|http).*URL|URL.*(?:valid|invalid|http)/i)).toBeVisible();
  expect(api.requests("POST", lookup)).toHaveLength(0);
  expect(api.requests("POST", links)).toHaveLength(0);

  await expect(openAction(page, mobileLink.code)).toBeVisible();
  await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(360);

  await destination(page).fill(mobileLink.destination_url);
  await expect(changeButton(page)).toBeVisible();
  await changeButton(page).press("Enter");
  await expect(newName(page)).toBeFocused();
  await expect(openAction(page, mobileLink.code)).toBeVisible();
  await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(360);

  await page.keyboard.press("Escape");
  await expect(newName(page)).toBeHidden();
  await expect(changeButton(page)).toBeFocused();
});

/**
 * @jest-environment ./tests/unit/frontend/jsdom-with-fetch.cjs
 * @jest-environment-options {"url":"http://localhost:8787/"}
 */
import { fireEvent, screen, within } from "@testing-library/dom";
import { afterEach, beforeEach, describe, expect, jest, test } from "@jest/globals";
import type { act as reactAct } from "react";
import type { Root } from "react-dom/client";
import type { Link } from "../../../frontend/src/api";

const url = "https://example.org/events?tag=web&tag=live#schedule";
const original: Link = { id: 12, destination_url: url, code: "spring-demo", clicks: 4, revision: 31 };
const revised: Link = { ...original, code: "summer-demo", clicks: 5, revision: 57 };
const generated: Link = { ...original, code: "K8x_vT2q", clicks: 0 };
const links = "/api/links";
const lookup = "/api/links/lookup";
const availability = "/api/codes/availability";
const rename = links + "/" + original.id;
const lostResponse = () => new TypeError("Connection closed before the write response arrived");

type Handler = (request: Request) => Response | Promise<Response>;
let routes: Map<string, Handler>;
let traffic: Request[];
let root: Root | undefined;
let act: typeof reactAct;

function route(method: string, path: string, handler: Handler) {
  routes.set(method + " " + path, handler);
}

function requests(method: string, path: string) {
  return traffic.filter((request) => request.method === method && new URL(request.url).pathname === path);
}

function json(body: object, status = 200) {
  return Response.json(body, { status });
}

beforeEach(() => {
  jest.useFakeTimers();
  routes = new Map();
  traffic = [];
  route("GET", links, () => json({ links: [] }));
  route("GET", availability, (request) =>
    json({ code: new URL(request.url).searchParams.get("code"), available: true }),
  );

  jest.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
    const request = input instanceof Request
      ? new Request(input, init)
      : new Request(new URL(input, window.location.origin), init);
    traffic.push(request);
    const key = request.method + " " + new URL(request.url).pathname;
    const handler = routes.get(key);
    if (!handler) throw new Error("Unexpected frontend request " + key);
    return handler(request);
  });
});

afterEach(async () => {
  const mounted = root;
  root = undefined;
  if (mounted) await act(async () => mounted.unmount());
  document.body.replaceChildren();
  jest.useRealTimers();
});

async function mount() {
  const host = document.createElement("div");
  host.id = "root";
  document.body.replaceChildren(host);

  // Load the real entry point afresh and retain its root for cleanup.
  let rendering!: ReturnType<typeof reactAct>;
  jest.isolateModules(() => {
    act = (require("react") as typeof import("react")).act;
    const reactDOM = require("react-dom/client") as typeof import("react-dom/client");
    const createRoot = reactDOM.createRoot;
    jest.spyOn(reactDOM, "createRoot").mockImplementation((...args) => {
      root = createRoot(...args);
      return root;
    });
    rendering = act(async () => {
      require("../../../frontend/src/main");
    });
  });
  await rendering;
}

const destination = () => screen.getByRole<HTMLInputElement>("textbox", { name: "Destination URL" });
function customName() {
  const field = screen.queryByRole<HTMLInputElement>("textbox", { name: /Custom short link/i });
  if (!field) throw new Error("A successful new-destination lookup should reveal the optional custom name.");
  return field;
}
const renameDraft = () => screen.getByRole<HTMLInputElement>("textbox", { name: /New short link/i });
const creation = () => within(screen.getByRole("region", { name: "Shorten a link" }));
const create = /^Shorten link$/i;
const save = /^Save changes$/i;

function change(input: HTMLInputElement, value: string) {
  return act(async () => {
    fireEvent.change(input, { target: { value } });
  });
}

function click(name: RegExp | string) {
  return act(async () => {
    fireEvent.click(screen.getByRole("button", { name }));
  });
}

async function clickIfOffered(name: RegExp) {
  const button = screen.queryByRole("button", { name });
  if (button) {
    await act(async () => {
      fireEvent.click(button);
    });
  }
}

function finishDebounce() {
  return act(async () => jest.advanceTimersByTimeAsync(350));
}

async function openRename(draft: string) {
  await change(destination(), url);
  await finishDebounce();
  expect(screen.queryByRole("button", { name: "Change short link" })).not.toBeNull();
  await click("Change short link");
  await change(renameDraft(), draft);
}

function shortAddress(link: Link) {
  return new URL("/" + link.code, window.location.origin).href;
}

describe("custom-name validation", () => {
  beforeEach(async () => {
    route("POST", lookup, () => json({ link: null }));
    await mount();
    await change(destination(), url);
    await finishDebounce();
  });

  test("omits the optional name when the field is blank", async () => {
    route("POST", links, () => json({ link: generated, created: true }, 201));

    expect(customName().value).toBe("");
    await click(create);
    const writes = requests("POST", links);
    expect(writes).toHaveLength(1);
    await expect(writes[0].json()).resolves.toStrictEqual({ destination_url: url });
  });

  test.each(["a2z", "pay-stand-2", "a".repeat(32), "api-docs", "assets2"])(
    "accepts the valid name %s without rewriting it",
    async (name) => {
      const confirmed = { ...generated, code: name };
      route("POST", links, () => json({ link: confirmed, created: true }, 201));

      await change(customName(), name);
      await finishDebounce();
      expect(requests("GET", availability).map((request) => new URL(request.url).searchParams.get("code")))
        .toEqual([name]);

      await click(create);
      const writes = requests("POST", links);
      expect(writes).toHaveLength(1);
      await expect(writes[0].json()).resolves.toStrictEqual({ destination_url: url, custom_code: name });
    },
  );

  test.each([
    ["too short", "ab"],
    ["too long", "a".repeat(33)],
    ["uppercase", "Paystand"],
    ["underscore", "pay_stand"],
    ["leading hyphen", "-paystand"],
    ["trailing hyphen", "paystand-"],
    ["adjacent hyphens", "pay--stand"],
    ["non-ASCII letter", "café"],
    ["interior whitespace", "pay stand"],
    ["the reserved api name", "api"],
    ["the reserved assets name", "assets"],
  ])("rejects %s before any name check or create write", async (_reason, invalid) => {
    const input = customName();
    await change(input, invalid);
    await act(async () => {
      fireEvent.blur(input);
    });
    await finishDebounce();
    await clickIfOffered(create);

    expect(input.value).toBe(invalid);
    expect(requests("GET", availability)).toHaveLength(0);
    expect(requests("POST", links)).toHaveLength(0);
  });
});

test("requires a name when renaming a generated code", async () => {
  route("POST", lookup, () => json({ link: generated }));

  await mount();
  await change(destination(), url);
  await finishDebounce();
  expect(screen.queryByRole("button", { name: "Change short link" })).not.toBeNull();
  await click("Change short link");
  expect(renameDraft().value).toBe("");

  await clickIfOffered(save);
  expect(requests("GET", availability)).toHaveLength(0);
  expect(requests("PATCH", rename)).toHaveLength(0);
});

describe("rename revisions", () => {
  test("keeps the captured revision and draft when a refresh sees a newer name", async () => {
    const refreshed = { ...original, code: "early-demo", revision: 46 };
    let current = original;
    route("GET", links, () => json({ links: [current] }));
    route("POST", lookup, () => json({ link: current }));
    route("PATCH", rename, () => json({
      error: { code: "stale_revision", message: "The short link changed. Review the latest version." },
      link: revised,
    }, 409));

    await mount();
    await openRename("autumn-demo");
    current = refreshed;
    await act(async () => {
      window.dispatchEvent(new PageTransitionEvent("pageshow", { persisted: true }));
    });
    expect(requests("GET", links).length).toBeGreaterThanOrEqual(2);
    expect(within(screen.getByRole("region", { name: "Your links" })).getByRole("link", {
      name: shortAddress(refreshed),
    })).toBeTruthy();
    expect(renameDraft().value).toBe("autumn-demo");

    await click(save);
    const writes = requests("PATCH", rename);
    expect(writes).toHaveLength(1);
    await expect(writes[0].json()).resolves.toStrictEqual({
      custom_code: "autumn-demo",
      expected_revision: original.revision,
    });
    expect(renameDraft().value).toBe("autumn-demo");
    expect(creation().queryAllByText(/summer-demo/).length).toBeGreaterThan(0);

    await clickIfOffered(save);
    expect(requests("PATCH", rename)).toHaveLength(1);

    const accepted = { ...revised, code: "autumn-demo", revision: 63 };
    route("PATCH", rename, () => {
      current = accepted;
      return json({ link: accepted });
    });
    await click(/Review latest/i);
    expect(renameDraft().value).toBe("autumn-demo");
    await click(save);
    const reviewedWrites = requests("PATCH", rename);
    expect(reviewedWrites).toHaveLength(2);
    await expect(reviewedWrites[1].json()).resolves.toStrictEqual({
      custom_code: "autumn-demo",
      expected_revision: revised.revision,
    });
    expect(creation().getByRole("link", { name: shortAddress(accepted) })).toBeTruthy();
  });

  test("accepts an already-current rename returned as 200 with a newer revision", async () => {
    route("GET", links, () => json({ links: [original] }));
    route("POST", lookup, () => json({ link: original }));
    route("PATCH", rename, () => {
      route("GET", links, () => json({ links: [revised] }));
      return json({ link: revised });
    });

    await mount();
    await openRename(revised.code);
    await click(save);

    const writes = requests("PATCH", rename);
    expect(writes).toHaveLength(1);
    await expect(writes[0].json()).resolves.toStrictEqual({
      custom_code: revised.code,
      expected_revision: original.revision,
    });
    expect(creation().getByRole("link", { name: shortAddress(revised) })).toBeTruthy();
    expect(screen.queryByRole("textbox", { name: /New short link/i })).toBeNull();
  });
});

describe("lost write responses", () => {
  test("uses a confirmed create response without a reconciliation lookup", async () => {
    route("POST", links, () => {
      route("GET", links, () => json({ links: [generated] }));
      return json({ link: generated, created: true }, 201);
    });

    await mount();
    await change(destination(), url);
    await click(create);

    expect(creation().getByRole("link", { name: shortAddress(generated) })).toBeTruthy();
    expect(requests("POST", links)).toHaveLength(1);
    expect(requests("POST", lookup)).toHaveLength(0);
  });

  test.each([
    { result: "committed", found: generated },
    { result: "absent", found: null },
  ])("looks up a lost create before allowing another write when the record is $result", async ({ found }) => {
    const recovery = Promise.withResolvers<Response>();
    route("POST", links, () => {
      if (found) route("GET", links, () => json({ links: [found] }));
      return Promise.reject(lostResponse());
    });
    route("POST", lookup, () => recovery.promise);

    await mount();
    await change(destination(), url);
    await click(create);
    await finishDebounce();

    expect(requests("POST", links)).toHaveLength(1);
    const reads = requests("POST", lookup);
    expect(reads).toHaveLength(1);
    expect(traffic.indexOf(reads[0])).toBeGreaterThan(traffic.indexOf(requests("POST", links)[0]));
    await expect(reads[0].json()).resolves.toStrictEqual({ destination_url: url });
    expect(creation().queryByRole("link", { name: shortAddress(generated) })).toBeNull();

    await clickIfOffered(create);
    expect(requests("POST", links)).toHaveLength(1);

    await act(async () => recovery.resolve(json({ link: found })));
    expect(requests("POST", links)).toHaveLength(1);

    if (found) {
      expect(creation().getByRole("link", { name: shortAddress(found) })).toBeTruthy();
    } else {
      expect(destination().value).toBe(url);
      expect(creation().queryByRole("link", { name: shortAddress(generated) })).toBeNull();
      route("POST", links, () => json({ link: generated, created: true }, 201));
      await click(create);
      const writes = requests("POST", links);
      expect(writes).toHaveLength(2);
      await expect(writes[1].json()).resolves.toStrictEqual({ destination_url: url });
    }
  });

  test("retries a failed reconciliation read without resending the create", async () => {
    route("POST", links, () => Promise.reject(lostResponse()));
    route("POST", lookup, () => json({
      error: { code: "storage_unavailable", message: "Try again shortly." },
    }, 503));

    await mount();
    await change(destination(), url);
    await click(create);

    expect(requests("POST", lookup)).toHaveLength(1);
    expect(screen.queryByRole("button", { name: create })).toBeNull();
    expect(destination().value).toBe(url);

    route("POST", lookup, () => json({ link: generated }));
    await click(/Check saved link/i);

    expect(requests("POST", lookup)).toHaveLength(2);
    expect(requests("POST", links)).toHaveLength(1);
    expect(creation().getByRole("link", { name: shortAddress(generated) })).toBeTruthy();
  });

  test("confirms a committed rename through lookup without issuing another PATCH", async () => {
    let current = original;
    route("GET", links, () => json({ links: [current] }));
    route("POST", lookup, () => json({ link: current }));
    route("PATCH", rename, () => {
      current = revised;
      return Promise.reject(lostResponse());
    });

    await mount();
    await openRename(revised.code);
    await click(save);
    await finishDebounce();

    const writes = requests("PATCH", rename);
    expect(writes).toHaveLength(1);
    await expect(writes[0].json()).resolves.toStrictEqual({
      custom_code: revised.code,
      expected_revision: original.revision,
    });
    const reads = requests("POST", lookup);
    expect(reads).toHaveLength(2);
    expect(traffic.indexOf(reads[1])).toBeGreaterThan(traffic.indexOf(writes[0]));
    await expect(reads[1].json()).resolves.toStrictEqual({ destination_url: url });
    expect(creation().getByRole("link", { name: shortAddress(revised) })).toBeTruthy();
    expect(screen.queryByRole("textbox", { name: /New short link/i })).toBeNull();
  });
});

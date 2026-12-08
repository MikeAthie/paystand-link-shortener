import { expect, test as base, type Page, type Request, type Route } from "@playwright/test";

export type Link = {
  id: number;
  destination_url: string;
  code: string;
  clicks: number;
  revision: number;
};

type Method = "GET" | "POST" | "PATCH";
type Handler = (route: Route) => void | Promise<void>;
type JsonObject = Record<string, unknown>;

type MockApi = {
  handle(method: Method, path: string, handler: Handler): void;
  requests(method: Method, path: string): Request[];
};

export function respond(route: Route, json: JsonObject, status = 200) {
  return route.fulfill({ status, json, headers: { "cache-control": "no-store" } });
}

export function holdResponse() {
  let capture!: (route: Route) => void;
  const intercepted = new Promise<Route>((resolve) => {
    capture = resolve;
  });

  return {
    hold: (route: Route) => capture(route),
    request: intercepted.then((route) => route.request()),
    release: async (json: JsonObject, status = 200) =>
      respond(await intercepted, json, status),
  };
}

export async function releaseLateRead(
  page: Page,
  pending: ReturnType<typeof holdResponse>,
  json: JsonObject,
) {
  await pending.release(json);
  const response = await (await pending.request).response();
  // A correctly aborted read has no response. Otherwise let the UI render it.
  if (response) await response.finished();
  await page.evaluate(() => new Promise<void>((resolve) => {
    requestAnimationFrame(() => requestAnimationFrame(() => resolve()));
  }));
}

export const test = base.extend<{ api: MockApi }>({
  api: async ({ context, baseURL }, use) => {
    if (!baseURL) throw new Error("A frontend base URL is required");

    const handlers = new Map<string, Handler>();
    const requests = new Map<string, Request[]>();
    const unexpected: string[] = [];
    const origin = new URL(baseURL).origin;

    await context.route(
      (url) => url.origin === origin && url.pathname.startsWith("/api/"),
      async (route) => {
        const request = route.request();
        const key = `${request.method()} ${new URL(request.url()).pathname}`;
        const recorded = requests.get(key) ?? [];
        recorded.push(request);
        requests.set(key, recorded);

        const handler = handlers.get(key);
        if (handler) {
          await handler(route);
        } else {
          unexpected.push(key);
          await respond(route, {
            error: { code: "route_not_found", message: "No response configured for this test." },
          }, 404);
        }
      },
    );

    await use({
      handle: (method, path, handler) => handlers.set(`${method} ${path}`, handler),
      requests: (method, path) => requests.get(`${method} ${path}`) ?? [],
    });
    expect(unexpected, "unexpected application API requests").toEqual([]);
  },
});

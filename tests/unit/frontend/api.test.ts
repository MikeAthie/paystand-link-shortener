import { beforeEach, describe, expect, jest, test } from "@jest/globals";
import { ApiError, createLink, listLinks, lookupLink, type Link } from "../../../frontend/src/api";

const origin = "http://localhost:8787";
const link: Link = {
  id: 12,
  destination_url: "https://Example.ORG/events/%2f?tag=a&tag=b#Schedule",
  code: "K8x_vT2q",
  clicks: 0,
  revision: 31,
};

// The second argument is the optional custom name from the create contract.
const create: (url: string, customCode?: string) => ReturnType<typeof createLink> = createLink;

function onlyRequest() {
  expect(fetch).toHaveBeenCalledTimes(1);
  const [input, init] = jest.mocked(fetch).mock.calls[0];
  return input instanceof Request ? new Request(input, init) : new Request(new URL(input, origin), init);
}

beforeEach(() => {
  jest.spyOn(globalThis, "fetch").mockRejectedValue(new Error("Unexpected fetch call"));
});

describe("link API client", () => {
  test("reads the saved link collection", async () => {
    const visited = { ...link, clicks: 7, revision: 48 };
    jest.mocked(fetch).mockResolvedValueOnce(Response.json({ links: [visited] }));

    await expect(listLinks()).resolves.toEqual({ links: [visited] });
    const request = onlyRequest();
    expect(request.url).toBe(origin + "/api/links");
    expect(request.method).toBe("GET");
  });

  test("puts the complete destination in the lookup body and forwards cancellation", async () => {
    const controller = new AbortController();
    jest.mocked(fetch).mockImplementationOnce((input, init) => {
      const signal = init?.signal ?? (input instanceof Request ? input.signal : undefined);
      return new Promise<Response>((_resolve, reject) => {
        if (signal?.aborted) {
          reject(signal.reason);
          return;
        }
        signal?.addEventListener("abort", () => reject(signal.reason), { once: true });
      });
    });

    const result = lookupLink(link.destination_url, controller.signal);
    const request = onlyRequest();
    expect(request.url).toBe(origin + "/api/links/lookup");
    expect(request.method).toBe("POST");
    expect(request.headers.get("content-type")).toMatch(/^application\/json\b/i);
    await expect(request.json()).resolves.toEqual({ destination_url: link.destination_url });

    const aborted = expect(result).rejects.toMatchObject({ name: "AbortError" });
    controller.abort();
    await aborted;
  }, 1_000);

  test("treats a completed lookup with no link as a successful result", async () => {
    jest.mocked(fetch).mockResolvedValueOnce(Response.json({ link: null }));
    await expect(lookupLink(link.destination_url, new AbortController().signal)).resolves.toEqual({
      link: null,
    });
    expect(fetch).toHaveBeenCalledTimes(1);
  });

  test.each([
    { status: 201, created: true, customCode: undefined, confirmed: link },
    { status: 200, created: false, customCode: "", confirmed: { ...link, clicks: 7 } },
  ])("preserves the $status result and omits a blank custom code", async ({ status, created, customCode, confirmed }) => {
    const reply = { link: confirmed, created };
    jest.mocked(fetch).mockResolvedValueOnce(Response.json(reply, { status }));

    await expect(create(link.destination_url, customCode)).resolves.toEqual(reply);
    const request = onlyRequest();
    expect(request.url).toBe(origin + "/api/links");
    expect(request.method).toBe("POST");
    expect(request.headers.get("content-type")).toMatch(/^application\/json\b/i);
    await expect(request.json()).resolves.toStrictEqual({ destination_url: link.destination_url });
  });

  test("[custom] sends a nonblank custom code with the original destination", async () => {
    const confirmed = { ...link, code: "spring-demo" };
    jest.mocked(fetch).mockResolvedValueOnce(Response.json({ link: confirmed, created: true }, { status: 201 }));

    await expect(create(link.destination_url, confirmed.code)).resolves.toEqual({
      link: confirmed,
      created: true,
    });
    const request = onlyRequest();
    expect(request.url).toBe(origin + "/api/links");
    expect(request.method).toBe("POST");
    await expect(request.json()).resolves.toStrictEqual({
      destination_url: link.destination_url,
      custom_code: "spring-demo",
    });
  });

  test.each([
    { status: 422, field: "destination_url", code: "invalid_destination", message: "Use an absolute HTTP(S) URL." },
    { status: 409, field: "custom_code", code: "code_taken", message: "That name was just taken." },
  ])("exposes the server's $field error for form feedback", async ({ status, field, code, message }) => {
    jest.mocked(fetch).mockResolvedValueOnce(Response.json({ error: { code, field, message } }, { status }));

    const result = create(link.destination_url, field === "custom_code" ? "spring-demo" : undefined);
    await expect(result).rejects.toBeInstanceOf(ApiError);
    await expect(result).rejects.toMatchObject({ field, message });
    expect(fetch).toHaveBeenCalledTimes(1);
  });

  test("reports an upstream HTML failure as a service error", async () => {
    jest.mocked(fetch).mockResolvedValueOnce(new Response("<h1>Bad Gateway</h1>", {
      status: 502,
      headers: { "Content-Type": "text/html" },
    }));

    const result = listLinks();
    await expect(result).rejects.toBeInstanceOf(ApiError);
    await expect(result).rejects.toHaveProperty("message", expect.stringMatching(/unavailable/i));
    expect(fetch).toHaveBeenCalledTimes(1);
  });

  test("surfaces a lost create response without retrying the write", async () => {
    const failure = new TypeError("Network connection closed after POST");
    jest.mocked(fetch).mockRejectedValueOnce(failure);

    await expect(create(link.destination_url)).rejects.toBe(failure);
    const request = onlyRequest();
    expect(request.method).toBe("POST");
  });
});

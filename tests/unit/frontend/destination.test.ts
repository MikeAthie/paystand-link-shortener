import { describe, expect, test } from "@jest/globals";
import { destination } from "../../../frontend/src/api";

describe("destination URL validation", () => {
  test.each([
    {
      case: "surrounding whitespace and original spelling",
      input: "  HTTPS://Example.ORG:443/a/%2f/?tag=a&tag=b#Section  ",
      expected: "HTTPS://Example.ORG:443/a/%2f/?tag=a&tag=b#Section",
    },
    {
      case: "local development host and port",
      input: "http://localhost:8787/demo",
      expected: "http://localhost:8787/demo",
    },
    {
      case: "bracketed IPv6 with an explicit port",
      input: "http://[::1]:8787/demo",
      expected: "http://[::1]:8787/demo",
    },
    {
      case: "internationalized host and path",
      input: "https://münich.example/café?section=résumé#détails",
      expected: "https://münich.example/café?section=résumé#détails",
    },
  ])("accepts $case", ({ input, expected }) => {
    expect(destination.parse(input)).toBe(expected);
  });

  test.each([
    ["a blank field", "   "],
    ["a scheme-relative URL", "//example.org"],
    ["a different protocol", "ftp://example.org"],
    ["a missing slash", "https:/example.org"],
    ["an empty authority that the URL parser would repair", "https:///example.org"],
    ["a query without a hostname", "https://?q=demo"],
    ["an empty port", "https://example.org:/path"],
    ["a signed port", "https://example.org:+443/path"],
    ["a nonnumeric port", "https://example.org:https/path"],
    ["a port beyond the valid range", "https://example.org:65536/path"],
    ["credentials in the authority", "https://name:secret@example.org/path"],
    ["an empty user-info prefix", "https://@example.org"],
    ["an embedded space", "https://example.org/a b"],
    ["an embedded tab", "https://exam\tple.org"],
    ["an embedded control character", "https://example.org/a\u0000b"],
    ["a backslash that the URL parser would repair", "https://example.org\\path"],
  ])("rejects %s", (_case, input) => {
    expect(destination.safeParse(input).success).toBe(false);
  });
});

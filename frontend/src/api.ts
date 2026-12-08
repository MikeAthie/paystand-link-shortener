import { z } from "zod";

const linkSchema = z.object({
  id: z.number().int().positive(),
  destination_url: z.string(),
  code: z.string(),
  clicks: z.number().int().nonnegative(),
  revision: z.number().int().positive(),
});
export type Link = z.infer<typeof linkSchema>;

const urlError = "Enter a valid destination starting with http:// or https://, with no spaces or sign-in details.";

export const destination = z.string().trim().refine((value) => {
  if (!/^https?:\/\//i.test(value) || /[\s\u0000-\u001f\u007f-\u009f\\]/u.test(value)) {
    return false;
  }
  const authority = value.replace(/^https?:\/\//i, "").split(/[/?#]/, 1)[0];
  if (!authority || authority.includes("@") || authority.endsWith(":")) return false;
  try {
    return Boolean(new URL(value).hostname);
  } catch {
    return false;
  }
}, urlError);

export const customCode = z.string()
  .min(3, "Use at least 3 characters.")
  .max(32, "Use at most 32 characters.")
  .regex(/^[a-z0-9]+(?:-[a-z0-9]+)*$/, "Use lowercase letters, numbers, and single hyphens between groups.")
  .refine((value) => value !== "api" && value !== "assets", "That name is reserved. Try another.");

const linkResponse = z.object({ link: linkSchema });
const lookupResponse = z.object({ link: linkSchema.nullable() });
const createResponse = z.object({ link: linkSchema, created: z.boolean() });
const listResponse = z.object({ links: z.array(linkSchema) });
const availabilityResponse = z.object({ code: z.string(), available: z.boolean() });
const errorResponse = z.object({
  error: z.object({ code: z.string(), message: z.string(), field: z.string().optional() }),
  link: linkSchema.optional(),
});

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
    readonly code?: string,
    readonly field?: string,
    readonly link?: Link,
  ) {
    super(message);
  }
}

async function request<T>(path: string, schema: z.ZodType<T>, options?: RequestInit): Promise<T> {
  const response = await fetch(path, options);
  if (!response.ok) {
    const { data } = errorResponse.safeParse(await response.json().catch(() => null));
    throw new ApiError(
      data?.error.message ?? "The link service is unavailable. Try again.",
      response.status,
      data?.error.code,
      data?.error.field,
      data?.link,
    );
  }
  return schema.parse(await response.json());
}

function jsonRequest(method: "POST" | "PATCH", body: object, signal?: AbortSignal): RequestInit {
  return {
    method,
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
    signal,
  };
}

export function listLinks() {
  return request("/api/links", listResponse);
}

export function lookupLink(value: string, signal?: AbortSignal) {
  return request("/api/links/lookup", lookupResponse, jsonRequest("POST", { destination_url: value }, signal));
}

export function createLink(value: string, code?: string) {
  return request("/api/links", createResponse, jsonRequest("POST", {
    destination_url: value,
    custom_code: code || undefined,
  }));
}

export function renameLink(id: number, code: string, revision: number) {
  return request("/api/links/" + id, linkResponse, jsonRequest("PATCH", {
    custom_code: code,
    expected_revision: revision,
  }));
}

export function checkAvailability(code: string, signal: AbortSignal) {
  const query = new URLSearchParams({ code });
  return request("/api/codes/availability?" + query, availabilityResponse, { signal });
}

export function shortAddress(code: string) {
  return new URL("/" + encodeURIComponent(code), window.location.origin).href;
}

import { z } from "zod";

export type Link = {
  id: number;
  destination_url: string;
  code: string;
  clicks: number;
  revision: number;
};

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

export class ApiError extends Error {
  constructor(message: string, readonly field?: string) {
    super(message);
  }
}

async function request<T>(path: string, options?: RequestInit): Promise<T> {
  const response = await fetch(path, options);
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    throw new ApiError(body?.error?.message ?? "The link service is unavailable. Try again.", body?.error?.field);
  }
  return response.json();
}

export function listLinks() {
  return request<{ links: Link[] }>("/api/links");
}

function sendDestination<T>(path: string, value: string, signal?: AbortSignal) {
  return request<T>(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ destination_url: value }),
    signal,
  });
}

export function lookupLink(value: string, signal: AbortSignal) {
  return sendDestination<{ link: Link | null }>("/api/links/lookup", value, signal);
}

export function createLink(value: string) {
  return sendDestination<{ link: Link; created: boolean }>("/api/links", value);
}

export function shortAddress(code: string) {
  return new URL("/" + encodeURIComponent(code), window.location.origin).href;
}

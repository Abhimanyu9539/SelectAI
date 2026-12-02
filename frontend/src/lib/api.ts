import { useQuery } from "@tanstack/react-query";

import type { QueryResult, User } from "./types";

/** A non-2xx answer from the API. `detail` is FastAPI's message, ready to show. */
export class ApiError extends Error {
  constructor(
    public status: number,
    public detail: string,
  ) {
    super(detail);
    this.name = "ApiError";
  }
}

/** Calls the API through the /api rewrite. Pass a JSON string as the body. */
export async function apiFetch<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  headers.set("Content-Type", "application/json");
  const res = await fetch(`/api${path}`, { ...init, headers });

  if (!res.ok) {
    // On the login page a 401 means a wrong password; reloading would hide the message.
    // A full page load (there's no router here), which also drops the old user's cached data.
    if (res.status === 401 && typeof window !== "undefined" && window.location.pathname !== "/login") {
      // eslint-disable-next-line @next/next/no-location-assign-relative-destination
      window.location.href = "/login";
    }
    throw new ApiError(res.status, await errorDetail(res));
  }
  if (res.status === 204) {
    return undefined as T;
  }
  return res.json();
}

async function errorDetail(res: Response): Promise<string> {
  try {
    const body = await res.json();
    if (typeof body.detail === "string") {
      return body.detail;
    }
  } catch {
    // Not JSON, for example when the API is down.
  }
  return `Something went wrong (${res.status}).`;
}

/** The signed-in user. */
export function useMe() {
  return useQuery({ queryKey: ["me"], queryFn: () => apiFetch<User>("/auth/me") });
}

/** Where the rows of a result are, as an API path. A share link has its own. */
export type ResultUrl = (format: "json" | "csv") => string;

/** For the results of the signed-in user's own questions. */
export function ownResultUrl(resultId: string): ResultUrl {
  return (format) => `/results/${resultId}?format=${format}`;
}

/** The rows behind an answer. The chart and the table share one fetch. Without a result yet, nothing is fetched. */
export function useResult(resultId: string | null, resultUrl: ResultUrl = ownResultUrl(resultId ?? "")) {
  const url = resultUrl("json");
  return useQuery({
    queryKey: ["result", url],
    queryFn: () => apiFetch<QueryResult>(url),
    enabled: resultId !== null,
    staleTime: Infinity, // A result never changes: running the query again makes a new one.
  });
}

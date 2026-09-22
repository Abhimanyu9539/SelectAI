import { afterEach, describe, expect, it, vi } from "vitest";

import { ApiError, apiFetch } from "./api";

function stubFetch(response: Response) {
  const fetchMock = vi.fn().mockResolvedValue(response);
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

function stubPage(pathname: string) {
  const location = { pathname, href: `http://localhost:3000${pathname}` };
  vi.stubGlobal("window", { location });
  return location;
}

function json(status: number, body: unknown) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

async function rejectionOf(call: Promise<unknown>): Promise<ApiError> {
  try {
    await call;
  } catch (e) {
    return e as ApiError;
  }
  throw new Error("expected the call to fail");
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("apiFetch", () => {
  it("adds the /api prefix, sends JSON and returns the parsed body", async () => {
    const fetchMock = stubFetch(json(200, { name: "Asha" }));

    const body = await apiFetch<{ name: string }>("/auth/me");

    expect(body).toEqual({ name: "Asha" });
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("/api/auth/me");
    expect(new Headers(init.headers).get("Content-Type")).toBe("application/json");
  });

  it("rejects a non-2xx response with ApiError holding the status and detail", async () => {
    stubFetch(json(409, { detail: "busy" }));

    const error = await rejectionOf(apiFetch("/conversations/x/resume"));

    expect(error).toBeInstanceOf(ApiError);
    expect(error.status).toBe(409);
    expect(error.detail).toBe("busy");
  });

  it("resolves a 204 to undefined", async () => {
    stubFetch(new Response(null, { status: 204 }));

    await expect(apiFetch("/auth/logout", { method: "POST" })).resolves.toBeUndefined();
  });

  it("sends the browser to /login on a 401", async () => {
    stubFetch(json(401, { detail: "Not signed in." }));
    const location = stubPage("/ask");

    await expect(apiFetch("/auth/me")).rejects.toBeInstanceOf(ApiError);

    expect(location.href).toBe("/login");
  });

  it("stays on the login page on a 401 there, so its message can show", async () => {
    stubFetch(json(401, { detail: "Wrong email or password." }));
    const location = stubPage("/login");

    const error = await rejectionOf(apiFetch("/auth/login", { method: "POST" }));

    expect(error.detail).toBe("Wrong email or password.");
    expect(location.href).toBe("http://localhost:3000/login");
  });
});

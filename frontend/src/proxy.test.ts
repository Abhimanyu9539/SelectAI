import { NextRequest } from "next/server";
import { getRedirectUrl, unstable_doesMiddlewareMatch } from "next/experimental/testing/server";
import { describe, expect, it } from "vitest";

import { config, proxy } from "./proxy";

describe("proxy", () => {
  it("sends a page request without the session cookie to /login", () => {
    const response = proxy(new NextRequest("http://localhost:3000/ask"));

    expect(getRedirectUrl(response)).toBe("http://localhost:3000/login");
  });

  it("lets a request with the session cookie through", () => {
    const request = new NextRequest("http://localhost:3000/ask", {
      headers: { cookie: "selectai_session=abc" },
    });

    expect(getRedirectUrl(proxy(request))).toBeNull();
  });

  it.each(["/", "/ask", "/c/123", "/history"])("runs on %s", (url) => {
    expect(unstable_doesMiddlewareMatch({ config, url })).toBe(true);
  });

  it.each(["/login", "/api/auth/me", "/_next/static/chunk.js", "/favicon.ico"])(
    "skips %s",
    (url) => {
      expect(unstable_doesMiddlewareMatch({ config, url })).toBe(false);
    },
  );
});

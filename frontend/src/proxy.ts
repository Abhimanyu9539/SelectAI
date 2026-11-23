import { NextResponse, type NextRequest } from "next/server";

// Next.js 16 runs this before a page renders (it was called middleware before).
// Only checks that the cookie exists; the API checks that it is valid.
export function proxy(request: NextRequest) {
  if (!request.cookies.has("selectai_session")) {
    const login = new URL("/login", request.url);
    const { pathname, search } = request.nextUrl;
    // The page to come back to, such as a share link. Sign-in goes to /ask by itself.
    if (pathname !== "/ask") {
      login.searchParams.set("next", pathname + search);
    }
    return NextResponse.redirect(login);
  }
  return NextResponse.next();
}

export const config = {
  // Every page except /login, the API, static files and the site icons.
  matcher: ["/((?!login|api/|_next/static|_next/image|favicon.ico|icon.svg).*)"],
};

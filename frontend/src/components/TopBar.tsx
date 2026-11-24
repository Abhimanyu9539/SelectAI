"use client";

import { LogOut } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";

import { LogoMark } from "@/components/LogoMark";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { apiFetch, useMe } from "@/lib/api";
import { cn } from "@/lib/utils";

const LINKS = [
  { href: "/ask", label: "Ask" },
  { href: "/history", label: "History" },
  { href: "/saved", label: "Saved" },
  { href: "/settings", label: "Settings" },
];

export function TopBar() {
  const pathname = usePathname();
  if (pathname === "/login") {
    return null;
  }
  return <SignedInBar pathname={pathname} />;
}

function SignedInBar({ pathname }: { pathname: string }) {
  const me = useMe();

  async function signOut() {
    try {
      await apiFetch("/auth/logout", { method: "POST" });
    } finally {
      // A full page load, so nothing of this user's stays in memory.
      // eslint-disable-next-line @next/next/no-location-assign-relative-destination
      window.location.href = "/login";
    }
  }

  return (
    <header className="bg-slate-900 text-slate-300">
      <nav className="flex h-16 items-center px-4 sm:gap-2 sm:px-6">
        <Link href="/ask" className="mr-2 flex items-center gap-2.5 text-lg font-semibold text-white sm:mr-6">
          <LogoMark />
          {/* On a phone only the mark shows; the name stays for screen readers. */}
          <span className="sr-only sm:not-sr-only">Select AI</span>
        </Link>
        {LINKS.map(({ href, label }) => {
          const active =
            pathname.startsWith(href) || (href === "/ask" && pathname.startsWith("/c/"));
          return (
            <Link
              key={href}
              href={href}
              aria-current={active ? "page" : undefined}
              className={cn(
                "rounded-lg px-1.5 py-2 text-sm font-medium whitespace-nowrap outline-none sm:px-4 hover:text-white focus-visible:ring-2 focus-visible:ring-ring",
                active && "bg-slate-800 text-white",
              )}
            >
              {label}
            </Link>
          );
        })}
        {me.data && (
          <div className="ml-auto flex items-center gap-2 sm:gap-3">
            <span className="hidden max-w-48 truncate text-sm text-white sm:inline">{me.data.name}</span>
            <Badge variant={me.data.role === "admin" ? "default" : "secondary"} className="hidden sm:inline-flex">
              {me.data.role}
            </Badge>
            <Button
              variant="ghost"
              size="sm"
              onClick={signOut}
              className="text-slate-300 hover:bg-slate-800 hover:text-white"
            >
              {/* On a phone only the icon fits next to the links. */}
              <LogOut aria-hidden className="sm:hidden" />
              <span className="sr-only sm:not-sr-only">Sign out</span>
            </Button>
          </div>
        )}
      </nav>
    </header>
  );
}

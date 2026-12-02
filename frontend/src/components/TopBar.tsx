"use client";

import { Settings } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";

import { AccountMenu } from "@/components/AccountMenu";
import { LogoMark } from "@/components/LogoMark";
import { useMe } from "@/lib/api";
import { cn } from "@/lib/utils";

const LINKS = [
  { href: "/ask", label: "Ask" },
  { href: "/dashboards", label: "Dashboards" },
  { href: "/history", label: "History" },
  { href: "/saved", label: "Saved" },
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
  const inSettings = pathname.startsWith("/settings");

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
                "rounded-lg px-1 py-2 text-sm font-medium whitespace-nowrap outline-none sm:px-4 hover:text-white focus-visible:ring-2 focus-visible:ring-ring",
                active && "bg-slate-800 text-white",
              )}
            >
              {label}
            </Link>
          );
        })}
        {/* About the app and the person, not the data, so apart from the links above. */}
        <div className="ml-auto flex items-center gap-1 sm:gap-2">
          {/* On a phone it's in the account menu instead, to leave room for the links. */}
          <Link
            href="/settings"
            aria-label="Settings"
            title="Settings"
            aria-current={inSettings ? "page" : undefined}
            className={cn(
              "hidden size-10 items-center justify-center rounded-lg transition-colors outline-none hover:bg-slate-800 hover:text-white focus-visible:ring-2 focus-visible:ring-ring sm:flex",
              inSettings && "bg-slate-800 text-white",
            )}
          >
            <Settings aria-hidden className="size-5" />
          </Link>
          {me.data && <AccountMenu user={me.data} />}
        </div>
      </nav>
    </header>
  );
}

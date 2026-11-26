"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { Suspense } from "react";

import { useMe } from "@/lib/api";
import { settingsTabs } from "@/lib/settingsTabs";
import { cn } from "@/lib/utils";

export default function SettingsLayout({ children }: LayoutProps<"/settings">) {
  return (
    <main className="mx-auto w-full max-w-6xl px-6 py-10 sm:py-14">
      <h1 className="font-heading text-4xl font-semibold tracking-tight">Settings</h1>
      <div className="mt-8 flex flex-col gap-8 md:flex-row md:gap-10">
        {/* The path of /settings/review/[id] is only known per request, so its page shell prerenders this gap. */}
        <Suspense fallback={<div className="md:w-44 md:shrink-0" />}>
          <Tabs />
        </Suspense>
        <div className="min-w-0 flex-1">{children}</div>
      </div>
    </main>
  );
}

/** A column on the left; on a phone, a row above the page that wraps. */
function Tabs() {
  const pathname = usePathname();
  const me = useMe();

  return (
    <nav aria-label="Settings" className="flex flex-wrap gap-1 md:w-44 md:shrink-0 md:flex-col">
      {settingsTabs(me.data?.role).map(({ href, label }) => {
        const active = pathname.startsWith(href);
        return (
          <Link
            key={href}
            href={href}
            aria-current={active ? "page" : undefined}
            className={cn(
              "rounded-lg px-3 py-2 text-sm font-medium text-muted-foreground outline-none hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring",
              active && "bg-card text-foreground shadow-sm",
            )}
          >
            {label}
          </Link>
        );
      })}
    </nav>
  );
}

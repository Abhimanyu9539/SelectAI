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
        <Suspense fallback={<div className="md:w-52 md:shrink-0" />}>
          <Tabs />
        </Suspense>
        <div className="min-w-0 flex-1">{children}</div>
      </div>
    </main>
  );
}

/** A column on the left that stays in view; on a phone, rows above the page that wrap. */
function Tabs() {
  const pathname = usePathname();
  const me = useMe();
  const tabs = settingsTabs(me.data?.role);
  // Staff have no Administration tabs, so no heading for them either.
  const groups = [...new Set(tabs.map((tab) => tab.group))];

  return (
    <nav aria-label="Settings" className="space-y-6 md:sticky md:top-8 md:w-52 md:shrink-0 md:self-start">
      {groups.map((group) => (
        <div key={group}>
          <p id={`settings-${group}`} className="px-3 text-xs font-semibold tracking-wide text-muted-foreground uppercase">
            {group}
          </p>
          <ul aria-labelledby={`settings-${group}`} className="mt-2 flex flex-wrap gap-1 md:flex-col">
            {tabs
              .filter((tab) => tab.group === group)
              .map(({ href, label, icon: Icon }) => {
                const active = pathname.startsWith(href);
                return (
                  <li key={href}>
                    <Link
                      href={href}
                      aria-current={active ? "page" : undefined}
                      className={cn(
                        "flex items-center gap-2.5 rounded-lg px-3 py-2 text-sm font-medium text-muted-foreground transition-colors outline-none hover:bg-foreground/5 hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring",
                        active && "bg-card text-foreground shadow-sm ring-1 ring-border hover:bg-card",
                      )}
                    >
                      <Icon aria-hidden className={cn("size-4 shrink-0", active && "text-primary")} />
                      {label}
                    </Link>
                  </li>
                );
              })}
          </ul>
        </div>
      ))}
    </nav>
  );
}

"use client";

import { ChevronDown, LogOut, Settings, UserRound } from "lucide-react";
import Link from "next/link";

import { Avatar } from "@/components/Avatar";
import { RoleBadge } from "@/components/RoleBadge";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuGroup,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { apiFetch } from "@/lib/api";
import type { User } from "@/lib/types";

async function signOut() {
  try {
    await apiFetch("/auth/logout", { method: "POST" });
  } finally {
    // A full page load, so nothing of this user's stays in memory.
    // eslint-disable-next-line @next/next/no-location-assign-relative-destination
    window.location.href = "/login";
  }
}

/** The avatar in the top bar. It opens who is signed in, their account page and Sign out. */
export function AccountMenu({ user }: { user: User }) {
  return (
    // Not modal: that would hide the page's scrollbar while the menu is open, and shift the page.
    <DropdownMenu modal={false}>
      <DropdownMenuTrigger
        aria-label={`${user.name}, account menu`}
        className="flex h-10 items-center gap-2 rounded-lg px-1.5 text-sm font-medium text-white transition-colors outline-none hover:bg-slate-800 focus-visible:ring-2 focus-visible:ring-ring aria-expanded:bg-slate-800"
      >
        <Avatar name={user.name} className="size-8 bg-slate-700 text-white" />
        {/* On a phone only the avatar fits next to the links. */}
        <span className="hidden max-w-40 truncate md:inline">{user.name}</span>
        <ChevronDown aria-hidden className="hidden size-4 text-slate-400 md:block" />
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" sideOffset={8} className="w-72 p-1.5">
        <DropdownMenuGroup>
          <DropdownMenuLabel className="flex items-center gap-3 p-2 font-normal">
            <Avatar name={user.name} />
            <div className="min-w-0 flex-1">
              <div className="flex items-center gap-2 text-sm font-semibold text-foreground">
                <span className="truncate">{user.name}</span>
                <RoleBadge role={user.role} />
              </div>
              <div className="mt-0.5 truncate">{user.email}</div>
            </div>
          </DropdownMenuLabel>
        </DropdownMenuGroup>
        <DropdownMenuSeparator className="-mx-1.5 my-1.5" />
        <DropdownMenuItem className="h-9 gap-2.5 px-2" render={<Link href="/settings/account" />}>
          <UserRound aria-hidden />
          My account
        </DropdownMenuItem>
        {/* From sm up it's in the top bar. */}
        <DropdownMenuItem className="h-9 gap-2.5 px-2 sm:hidden" render={<Link href="/settings" />}>
          <Settings aria-hidden />
          Settings
        </DropdownMenuItem>
        <DropdownMenuSeparator className="-mx-1.5 my-1.5" />
        <DropdownMenuItem className="h-9 gap-2.5 px-2" onClick={signOut}>
          <LogOut aria-hidden />
          Sign out
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

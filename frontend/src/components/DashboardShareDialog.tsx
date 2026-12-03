"use client";

import { useQuery } from "@tanstack/react-query";
import { Plus, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";

import { Avatar } from "@/components/Avatar";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogClose,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { apiFetch, useMe } from "@/lib/api";
import type { FoundUser, SharedWith } from "@/lib/types";
import { useSubmit } from "@/lib/useSubmit";

/** The lookup finds nobody for less. */
const MIN_SEARCH = 2;

/** The owner's Share button, and its dialog with the people who can see the dashboard. */
export function DashboardShareDialog({ dashboardId }: { dashboardId: string }) {
  const [open, setOpen] = useState(false);

  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger render={<Button variant="outline" size="lg" />}>Share</DialogTrigger>
      <DialogContent className="max-h-[calc(100dvh-2rem)] overflow-y-auto sm:max-w-md">
        <DialogHeader>
          <DialogTitle>Share this dashboard</DialogTitle>
          <DialogDescription>
            People you add can see this dashboard, refresh it and comment. They need access to every table its reports
            use.
          </DialogDescription>
        </DialogHeader>
        <Shares url={`/dashboards/${dashboardId}/shares`} onSaved={() => setOpen(false)} />
      </DialogContent>
    </Dialog>
  );
}

function Shares({ url, onSaved }: { url: string; onSaved: () => void }) {
  // Fetched each time the dialog opens, and not again while it is open: Save replaces the whole list, so starting from
  // an old one could take someone off it.
  const shares = useQuery({
    queryKey: ["dashboard-shares", url],
    queryFn: () => apiFetch<SharedWith[]>(url),
    gcTime: 0,
    staleTime: Infinity,
  });
  if (shares.data) {
    return <People url={url} saved={shares.data} onSaved={onSaved} />;
  }
  return shares.error ? (
    <p role="alert" className="text-destructive">
      {shares.error.message}
    </p>
  ) : (
    <p className="text-muted-foreground">Loading who it is shared with…</p>
  );
}

/** The share list as it is being changed. Nothing is shared or taken away until Save. */
function People({ url, saved, onSaved }: { url: string; saved: SharedWith[]; onSaved: () => void }) {
  const me = useMe();
  const { pending, error, submit } = useSubmit();
  const [people, setPeople] = useState(saved);
  const search = useRef<HTMLInputElement>(null);
  const [text, setText] = useState("");
  const [q, setQ] = useState("");

  // Search 300 ms after the last key, not on every key.
  useEffect(() => {
    const timer = setTimeout(() => setQ(text.trim()), 300);
    return () => clearTimeout(timer);
  }, [text]);

  const searching = text.trim().length >= MIN_SEARCH && q.length >= MIN_SEARCH;
  const found = useQuery({
    queryKey: ["user-lookup", q],
    queryFn: () => apiFetch<FoundUser[]>(`/users/lookup?q=${encodeURIComponent(q)}`),
    enabled: searching,
  });
  const taken = new Set([me.data?.id, ...people.map((p) => p.user_id)]);
  const others = found.data?.filter((user) => !taken.has(user.id));
  const changed = people.length !== saved.length || people.some((p) => !saved.some((s) => s.user_id === p.user_id));

  function add({ id, name, email }: FoundUser) {
    setPeople([...people, { user_id: id, name, email }]);
    setText("");
    search.current?.focus();
  }

  function remove(person: SharedWith) {
    setPeople(people.filter((p) => p !== person));
    search.current?.focus();
  }

  async function save() {
    await apiFetch(url, { method: "PUT", body: JSON.stringify({ user_ids: people.map((p) => p.user_id) }) });
    onSaved();
  }

  return (
    <>
      {/* min-w-0 here and below: a long name is cut short instead of making the dialog's grid wider than the dialog. */}
      <div className="min-w-0 space-y-2">
        <Input
          autoFocus
          ref={search}
          type="search"
          aria-label="Add people"
          placeholder="Add people by name or email"
          autoComplete="off"
          value={text}
          onChange={(event) => setText(event.target.value)}
          className="h-9"
        />
        {searching && (
          <div aria-live="polite" className="max-h-48 overflow-y-auto rounded-lg border">
            {others?.length ? (
              <ul aria-label="People found" className="divide-y">
                {others.map((user) => (
                  <li key={user.id}>
                    <button
                      type="button"
                      onClick={() => add(user)}
                      className="flex w-full items-center gap-3 px-3 py-2 text-left outline-none hover:bg-muted focus-visible:bg-muted"
                    >
                      <Person name={user.name} email={user.email} />
                      <Plus aria-hidden className="size-4 shrink-0 text-muted-foreground" />
                      <span className="sr-only">Add</span>
                    </button>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="px-3 py-2 text-muted-foreground">
                {found.error?.message ?? (others ? `Nobody else matches “${q}”.` : "Searching…")}
              </p>
            )}
          </div>
        )}
      </div>

      <div className="min-w-0">
        <p className="font-medium">People with access</p>
        {people.length === 0 ? (
          <p className="mt-1 text-muted-foreground">Only you can see this dashboard.</p>
        ) : (
          <ul aria-label="People with access" className="mt-1 max-h-64 divide-y overflow-y-auto">
            {people.map((person) => (
              <li key={person.user_id} className="flex items-center gap-3 py-2">
                <Person name={person.name} email={person.email} />
                <Button
                  variant="ghost"
                  size="icon-sm"
                  aria-label={`Remove ${person.name}`}
                  title="Remove"
                  onClick={() => remove(person)}
                >
                  <X aria-hidden />
                </Button>
              </li>
            ))}
          </ul>
        )}
      </div>

      {error && (
        <p role="alert" className="break-words text-destructive">
          {error}
        </p>
      )}
      <DialogFooter>
        <DialogClose render={<Button variant="outline" />}>Cancel</DialogClose>
        <Button disabled={pending || !changed} onClick={() => submit(save)}>
          Save
        </Button>
      </DialogFooter>
    </>
  );
}

function Person({ name, email }: { name: string; email: string }) {
  return (
    <>
      <Avatar name={name} className="size-8" />
      <span className="min-w-0 flex-1">
        <span className="block truncate font-medium">{name}</span>
        <span className="block truncate text-muted-foreground">{email}</span>
      </span>
    </>
  );
}

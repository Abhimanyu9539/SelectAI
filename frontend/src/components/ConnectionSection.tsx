"use client";

import { useQuery } from "@tanstack/react-query";
import { useSearchParams } from "next/navigation";
import { Fragment, type ReactNode, Suspense } from "react";

import { Alert, AlertDescription } from "@/components/ui/alert";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { apiFetch } from "@/lib/api";
import type { Connection } from "@/lib/types";

type Props = {
  title: string;
  description: string;
  /** What to show for the picked database. */
  children: (connectionId: string) => ReactNode;
};

/** A settings page about one database at a time: the one in ?connection=, or else the first. */
export function ConnectionSection(props: Props) {
  // The address is only known per request, so the page shell prerenders this fallback.
  return (
    <Suspense fallback={<p className="text-muted-foreground">Loading…</p>}>
      <Picked {...props} />
    </Suspense>
  );
}

function Picked({ title, description, children }: Props) {
  const asked = useSearchParams().get("connection");
  const connections = useQuery({
    queryKey: ["connections"],
    queryFn: () => apiFetch<Connection[]>("/connections"),
  });

  if (connections.isPending) {
    return <p className="text-muted-foreground">Loading…</p>;
  }
  if (connections.isError) {
    return (
      <Alert variant="destructive">
        <AlertDescription>{connections.error.message}</AlertDescription>
      </Alert>
    );
  }

  const items = connections.data.map((c) => ({ value: c.id, label: c.status === "disabled" ? `${c.name} (off)` : c.name }));
  const picked = (items.find((item) => item.value === asked) ?? items[0])?.value;

  return (
    <section>
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h2 className="font-heading text-2xl font-semibold">{title}</h2>
          <p className="mt-1 text-muted-foreground">{description}</p>
        </div>
        {picked && (
          <Select
            items={items}
            value={picked}
            // In the address and not in state, so a link to another database always wins.
            onValueChange={(id) => id && window.history.replaceState(null, "", `?connection=${encodeURIComponent(id)}`)}
          >
            <SelectTrigger aria-label="Database" className="w-52 bg-card data-[size=default]:h-9">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {items.map((item) => (
                <SelectItem key={item.value} value={item.value}>
                  {item.label}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        )}
      </div>
      <div className="mt-4">
        {picked ? (
          <Fragment key={picked}>{children(picked)}</Fragment>
        ) : (
          <p className="text-muted-foreground">Connect a database first.</p>
        )}
      </div>
    </section>
  );
}

"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus } from "lucide-react";
import { useState } from "react";

import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogClose,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { apiFetch, useMe } from "@/lib/api";
import { engineName, timeAgo } from "@/lib/format";
import type { AdminConnection } from "@/lib/types";
import { useSubmit } from "@/lib/useSubmit";
import { cn } from "@/lib/utils";

export default function ConnectionsPage() {
  const me = useMe();
  const [connecting, setConnecting] = useState(false);
  const connections = useQuery({
    queryKey: ["connections"],
    queryFn: () => apiFetch<AdminConnection[]>("/connections"),
  });

  // Staff can list connections too, so unlike the other admin pages the list doesn't refuse them.
  if (me.data?.role === "staff") {
    return <Problem message="Only admins can do this." />;
  }
  if (connections.isPending || me.isPending) {
    return <p className="text-muted-foreground">Loading the connections…</p>;
  }
  if (connections.isError) {
    return <Problem message={connections.error.message} />;
  }

  return (
    <section>
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h2 className="font-heading text-2xl font-semibold">Connections</h2>
          <p className="mt-1 text-muted-foreground">Staff can&rsquo;t see or ask about a database that is off.</p>
        </div>
        <Button size="lg" onClick={() => setConnecting(true)}>
          <Plus aria-hidden data-icon="inline-start" />
          Connect a database
        </Button>
      </div>

      <div className="mt-4 overflow-x-auto rounded-2xl border bg-card shadow-sm">
        <table className="w-full text-sm">
          <thead className="bg-muted/60 text-left text-xs text-muted-foreground">
            <tr>
              {["Name", "Engine", "Status", "Tables", "Last synced", "Rows per second"].map((heading) => (
                <th key={heading} scope="col" className="px-4 py-2.5 font-medium whitespace-nowrap">
                  {heading}
                </th>
              ))}
              <td />
            </tr>
          </thead>
          <tbody>
            {connections.data.map((connection) => (
              <ConnectionRow key={connection.id} connection={connection} />
            ))}
          </tbody>
        </table>
      </div>

      <Dialog open={connecting} onOpenChange={setConnecting}>
        <DialogContent className="sm:max-w-md">
          <ConnectForm onDone={() => setConnecting(false)} />
        </DialogContent>
      </Dialog>
    </section>
  );
}

function Problem({ message }: { message: string }) {
  return (
    <Alert variant="destructive">
      <AlertDescription>{message}</AlertDescription>
    </Alert>
  );
}

function ConnectionRow({ connection }: { connection: AdminConnection }) {
  const queryClient = useQueryClient();
  const { pending, error, submit } = useSubmit();
  const off = connection.status === "disabled";

  function send(path: string, init: RequestInit) {
    submit(async () => {
      await apiFetch(`/connections/${connection.id}${path}`, init);
      await queryClient.invalidateQueries({ queryKey: ["connections"] });
      await queryClient.invalidateQueries({ queryKey: ["schema", connection.id] });
    });
  }

  return (
    <tr className="border-t">
      <td className="px-4 py-3">
        <span className="font-mono font-medium">{connection.name}</span>
        {error && (
          <p role="alert" className="mt-1 text-destructive">
            {error}
          </p>
        )}
      </td>
      <td className="px-4 py-3">{engineName(connection.engine)}</td>
      <td className="px-4 py-3">
        <span className={cn("flex items-center gap-2", off ? "text-muted-foreground" : "text-emerald-700")}>
          <span aria-hidden className={cn("size-2 rounded-full", off ? "bg-slate-400" : "bg-emerald-500")} />
          {off ? "Off" : "On"}
        </span>
      </td>
      <td className="px-4 py-3">{connection.table_count}</td>
      <td className="px-4 py-3 whitespace-nowrap">
        {connection.last_synced_at ? (
          <time dateTime={connection.last_synced_at} title={new Date(connection.last_synced_at).toLocaleString()}>
            {timeAgo(connection.last_synced_at)}
          </time>
        ) : (
          "Never"
        )}
      </td>
      <td className="px-4 py-3">
        {connection.rows_per_second === null ? "—" : Math.round(connection.rows_per_second).toLocaleString()}
      </td>
      <td className="px-4 py-3">
        <div className="flex justify-end gap-2">
          <Button
            variant="outline"
            aria-label={`Sync schema of ${connection.name}`}
            disabled={pending}
            onClick={() => send("/sync-schema", { method: "POST" })}
          >
            Sync schema
          </Button>
          <Button
            variant="outline"
            aria-label={`Turn ${off ? "on" : "off"} ${connection.name}`}
            disabled={pending}
            onClick={() => send("", { method: "PATCH", body: JSON.stringify({ status: off ? "ok" : "disabled" }) })}
            className="w-20"
          >
            {off ? "Turn on" : "Turn off"}
          </Button>
        </div>
      </td>
    </tr>
  );
}

function ConnectForm({ onDone }: { onDone: () => void }) {
  const queryClient = useQueryClient();
  const { pending, error, submit } = useSubmit();

  function connect(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    submit(async () => {
      await apiFetch("/connections", {
        method: "POST",
        body: JSON.stringify({ name: form.get("name"), engine: "postgresql", url: form.get("url") }),
      });
      await queryClient.invalidateQueries({ queryKey: ["connections"] });
      onDone();
    });
  }

  return (
    <form onSubmit={connect} className="grid gap-4">
      <DialogHeader>
        <DialogTitle>Connect a database</DialogTitle>
        <DialogDescription>Only admins can use it until you give others access in Access.</DialogDescription>
      </DialogHeader>
      <label className="flex flex-col gap-1.5 font-medium">
        Name
        <Input name="name" autoComplete="off" required />
      </label>
      {/* The only engine there is, so there's nothing to pick. */}
      <div className="flex flex-col gap-1.5 font-medium">
        Engine
        <p className="font-normal text-muted-foreground">{engineName("postgresql")}</p>
      </div>
      <label className="flex flex-col gap-1.5 font-medium">
        URL
        {/* Hidden as it is typed, because it holds the login's password. */}
        <Input name="url" type="password" autoComplete="off" required placeholder="postgresql://user:password@host:5432/database" />
        <span className="font-normal text-muted-foreground">Use a read-only login.</span>
      </label>
      {error && (
        <p role="alert" className="break-words text-destructive">
          {error}
        </p>
      )}
      <DialogFooter>
        <DialogClose render={<Button variant="outline" />}>Cancel</DialogClose>
        <Button type="submit" disabled={pending}>
          {pending ? "Connecting…" : "Connect"}
        </Button>
      </DialogFooter>
    </form>
  );
}

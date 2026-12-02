"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { LayoutDashboard } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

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
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { apiFetch } from "@/lib/api";
import { MAX_REPORT_NAME } from "@/lib/pinFlow";
import type { DashboardSummary, DashboardView, ReportView } from "@/lib/types";
import { useAddReport, type ReportSource } from "@/lib/useAddReport";
import { useSubmit } from "@/lib/useSubmit";
import { cn } from "@/lib/utils";

type Pinned = { dashboard: string; url: string };
type Item<T> = { value: T; label: string };

const NEW = "new";
const REFRESH: Item<ReportView["refresh_mode"]>[] = [
  { value: "with_dashboard", label: "With the dashboard" },
  { value: "manual", label: "Only when I refresh it" },
];

/** A button that puts an answer or a saved query on one of the user's dashboards, or on a new one. */
export function PinDialog({
  label,
  source,
  connectionId,
  name,
  quiet = false,
}: {
  label: string;
  source: ReportSource;
  /** A dashboard takes reports from one database only, so only those on this one are offered. */
  connectionId: string;
  /** What the report is called unless the user changes it. */
  name: string;
  /** For a row of small buttons: without the frame, and on a phone without the words. */
  quiet?: boolean;
}) {
  const [open, setOpen] = useState(false);
  const [pinned, setPinned] = useState<Pinned | null>(null);

  return (
    <>
      <Dialog open={open} onOpenChange={setOpen}>
        <DialogTrigger render={<Button variant={quiet ? "ghost" : "outline"} />}>
          <LayoutDashboard aria-hidden data-icon="inline-start" />
          <span className={quiet ? "max-sm:sr-only" : undefined}>{label}</span>
        </DialogTrigger>
        <DialogContent className="max-h-[calc(100dvh-2rem)] overflow-y-auto">
          <DialogHeader>
            <DialogTitle>{label}</DialogTitle>
            <DialogDescription>It becomes a report there, which can be refreshed.</DialogDescription>
          </DialogHeader>
          <PinForm
            source={source}
            connectionId={connectionId}
            name={name}
            onPinned={(done) => {
              setPinned(done);
              setOpen(false);
            }}
          />
        </DialogContent>
      </Dialog>
      {pinned && (
        <p role="status" className={cn("order-last basis-full text-sm text-emerald-700", quiet && "px-2 pb-1")}>
          Pinned to{" "}
          <Link href={pinned.url} className="font-medium underline underline-offset-4">
            {pinned.dashboard}
          </Link>
          .
        </p>
      )}
    </>
  );
}

function PinForm({
  source,
  connectionId,
  name: startName,
  onPinned,
}: {
  source: ReportSource;
  connectionId: string;
  name: string;
  onPinned: (pinned: Pinned) => void;
}) {
  const queryClient = useQueryClient();
  const addReport = useAddReport();
  const { pending, error, submit } = useSubmit();
  const dashboards = useQuery({
    queryKey: ["dashboards"],
    queryFn: () => apiFetch<DashboardSummary[]>("/dashboards"),
  });
  const [picked, setPicked] = useState<string | null>(null);
  const [newName, setNewName] = useState("");
  const [folder, setFolder] = useState("");
  const [name, setName] = useState(startName);
  const [refreshMode, setRefreshMode] = useState<ReportView["refresh_mode"]>("with_dashboard");

  if (dashboards.isPending) {
    return <p className="text-muted-foreground">Loading your dashboards…</p>;
  }

  const own = (dashboards.data ?? []).filter((d) => d.is_owner && d.connection_id === connectionId);
  const items = [...own.map((d) => ({ value: d.id, label: d.name })), { value: NEW, label: "New dashboard…" }];
  const chosenId = picked ?? items[0].value;
  const chosen = own.find((d) => d.id === chosenId);

  async function create() {
    const created = await apiFetch<DashboardView>("/dashboards", {
      method: "POST",
      body: JSON.stringify({ name: newName, folder, connection_id: connectionId }),
    });
    await queryClient.invalidateQueries({ queryKey: ["dashboards"] });
    // Now one of the list: if the pin itself is refused, trying again doesn't make a second dashboard.
    setPicked(created.id);
    return created;
  }

  function pin(event: React.FormEvent) {
    event.preventDefault();
    submit(async () => {
      const dashboard = chosen ?? (await create());
      const url = await addReport(dashboard.id, { ...source, name, refresh_mode: refreshMode });
      onPinned({ dashboard: dashboard.name, url });
    });
  }

  const problem = error ?? dashboards.error?.message;

  return (
    <form onSubmit={pin} className="grid min-w-0 gap-4">
      <Choice label="Dashboard" items={items} value={chosenId} onPick={setPicked} />
      {!chosen && (
        <>
          <label className="flex flex-col gap-1.5 font-medium">
            Name of the new dashboard
            <Input
              value={newName}
              maxLength={80}
              autoComplete="off"
              placeholder="e.g. Plant daily review"
              onChange={(event) => setNewName(event.target.value)}
            />
          </label>
          <label className="flex flex-col gap-1.5 font-medium">
            Folder (optional)
            <Input
              value={folder}
              maxLength={40}
              autoComplete="off"
              placeholder="e.g. Production"
              onChange={(event) => setFolder(event.target.value)}
            />
          </label>
        </>
      )}
      <label className="flex flex-col gap-1.5 font-medium">
        Report name
        <Input
          value={name}
          maxLength={MAX_REPORT_NAME}
          autoComplete="off"
          onChange={(event) => setName(event.target.value)}
        />
      </label>
      <Choice label="Refresh" items={REFRESH} value={refreshMode} onPick={setRefreshMode} />
      {problem && (
        <p role="alert" className="break-words text-destructive">
          {problem}
        </p>
      )}
      <DialogFooter>
        <DialogClose render={<Button variant="outline" />}>Cancel</DialogClose>
        <Button type="submit" disabled={pending || !name.trim() || (!chosen && !newName.trim())}>
          {chosen ? "Pin report" : "Create and pin"}
        </Button>
      </DialogFooter>
    </form>
  );
}

function Choice<T extends string>({
  label,
  items,
  value,
  onPick,
}: {
  label: string;
  items: Item<T>[];
  value: T;
  onPick: (value: T) => void;
}) {
  return (
    <div className="flex min-w-0 flex-col gap-1.5 font-medium">
      <span aria-hidden>{label}</span>
      <Select items={items} value={value} onValueChange={(next) => next && onPick(next)}>
        <SelectTrigger aria-label={label} className="w-full">
          <SelectValue />
        </SelectTrigger>
        <SelectContent alignItemWithTrigger={false}>
          {items.map((item) => (
            <SelectItem key={item.value} value={item.value}>
              {item.label}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
    </div>
  );
}

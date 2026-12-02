"use client";

import { useQuery } from "@tanstack/react-query";
import { Database, LayoutDashboard, Plus } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { DashboardSettingsDialog } from "@/components/DashboardSettingsDialog";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button, buttonVariants } from "@/components/ui/button";
import { apiFetch } from "@/lib/api";
import { groupByFolder } from "@/lib/dashboards";
import { timeAgo } from "@/lib/format";
import { scheduleLabel } from "@/lib/schedule";
import type { DashboardSummary } from "@/lib/types";
import { cn } from "@/lib/utils";

export default function DashboardsPage() {
  const router = useRouter();
  const [creating, setCreating] = useState(false);
  const dashboards = useQuery({
    queryKey: ["dashboards"],
    queryFn: () => apiFetch<DashboardSummary[]>("/dashboards"),
  });

  return (
    <main className="mx-auto w-full max-w-5xl px-6 py-10 sm:py-14">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="font-heading text-4xl font-semibold tracking-tight">Dashboards</h1>
          <p className="mt-2 text-lg text-muted-foreground">Answers worth watching, together on one page and kept up to date.</p>
        </div>
        <Button className="h-10 px-4 text-base" onClick={() => setCreating(true)}>
          <Plus aria-hidden data-icon="inline-start" />
          New dashboard
        </Button>
      </div>

      <div className="mt-8 space-y-8">
        {dashboards.isPending ? (
          <p className="text-muted-foreground">Loading your dashboards…</p>
        ) : dashboards.isError ? (
          <Alert variant="destructive">
            <AlertDescription>{dashboards.error.message}</AlertDescription>
          </Alert>
        ) : dashboards.data.length === 0 ? (
          <div className="rounded-2xl border border-dashed bg-card px-6 py-12 text-center">
            <p className="font-medium">No dashboards yet</p>
            <p className="mt-1 text-sm text-muted-foreground">
              Those you create, and those shared with you, show up here.
            </p>
          </div>
        ) : (
          groupByFolder(dashboards.data).map((group) => (
            <section key={group.folder}>
              <h2 className="font-heading text-xl font-semibold">{group.folder}</h2>
              <ul
                aria-label={`Dashboards in ${group.folder}`}
                className="mt-3 divide-y overflow-hidden rounded-2xl border bg-card shadow-sm"
              >
                {group.dashboards.map((dashboard) => (
                  <Row key={dashboard.id} dashboard={dashboard} />
                ))}
              </ul>
            </section>
          ))
        )}
      </div>

      <DashboardSettingsDialog
        open={creating}
        onClose={() => setCreating(false)}
        onDone={(created) => router.push(`/dashboards/${created.id}`)}
      />
    </main>
  );
}

function Row({ dashboard }: { dashboard: DashboardSummary }) {
  const { report_count: reports, last_refreshed_at: refreshedAt } = dashboard;
  return (
    <li className="relative flex items-center gap-4 px-4 py-4 transition-colors hover:bg-muted/40 sm:px-5">
      <span className="hidden size-10 shrink-0 items-center justify-center rounded-lg bg-primary/10 text-primary sm:flex">
        <LayoutDashboard aria-hidden className="size-5" />
      </span>
      <div className="min-w-0 flex-1">
        {/* The link covers the whole row, so a click anywhere opens the dashboard. */}
        <Link
          href={`/dashboards/${dashboard.id}`}
          className="font-medium break-words outline-none after:absolute after:inset-0 focus-visible:after:ring-2 focus-visible:after:ring-ring focus-visible:after:ring-inset"
        >
          {dashboard.name}
        </Link>
        <p className="mt-1.5 flex flex-wrap items-center gap-2 text-sm text-muted-foreground">
          <Badge variant="outline" className="font-mono">
            <Database aria-hidden />
            {dashboard.connection_name}
          </Badge>
          <span>
            {reports} {reports === 1 ? "report" : "reports"} ·{" "}
            {refreshedAt ? (
              <time dateTime={refreshedAt} title={new Date(refreshedAt).toLocaleString()}>
                last refreshed {timeAgo(refreshedAt)}
              </time>
            ) : (
              "not refreshed yet"
            )}{" "}
            · {scheduleLabel(dashboard.schedule)}
            {!dashboard.is_owner && ` · shared by ${dashboard.owner_name}`}
          </span>
        </p>
      </div>
      <span aria-hidden className={cn(buttonVariants({ variant: "outline", size: "lg" }), "hidden px-4 sm:inline-flex")}>
        Open
      </span>
    </li>
  );
}

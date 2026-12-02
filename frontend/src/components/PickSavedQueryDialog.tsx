"use client";

import { useQuery } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog";
import { apiFetch } from "@/lib/api";
import { chartTypeLabel } from "@/lib/dashboardLayout";
import { timeAgo } from "@/lib/format";
import type { DashboardView, SavedQuery } from "@/lib/types";
import { useAddReport } from "@/lib/useAddReport";
import { useSubmit } from "@/lib/useSubmit";

/** A button that lists the user's saved queries on the dashboard's database. Picking one adds it as a report. */
export function PickSavedQueryDialog({ dashboard }: { dashboard: DashboardView }) {
  const router = useRouter();
  const [open, setOpen] = useState(false);

  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger render={<Button variant="outline" className="h-10 px-4" />}>Pick from saved queries</DialogTrigger>
      <DialogContent className="sm:max-w-lg">
        <DialogHeader>
          <DialogTitle>Pick from saved queries</DialogTitle>
          <DialogDescription>
            Yours on {dashboard.connection_name}. The one you pick is run now, for today&rsquo;s numbers.
          </DialogDescription>
        </DialogHeader>
        <SavedQueries
          dashboard={dashboard}
          onAdded={(url) => {
            setOpen(false);
            // The new report's card scrolls itself into view.
            router.replace(url, { scroll: false });
          }}
        />
      </DialogContent>
    </Dialog>
  );
}

function SavedQueries({ dashboard, onAdded }: { dashboard: DashboardView; onAdded: (url: string) => void }) {
  const addReport = useAddReport();
  const { pending, error, submit } = useSubmit();
  const saved = useQuery({
    queryKey: ["saved-queries", dashboard.connection_id],
    queryFn: () => apiFetch<SavedQuery[]>(`/saved-queries?connection_id=${encodeURIComponent(dashboard.connection_id)}`),
  });
  const problem = error ?? saved.error?.message;

  return (
    <>
      {saved.isPending && <p className="text-muted-foreground">Loading your saved queries…</p>}
      {saved.data?.length === 0 && (
        <p className="text-muted-foreground">You have none on this database yet. Choose Save query under an answer.</p>
      )}
      {saved.data && saved.data.length > 0 && (
        <ul aria-label="Your saved queries" className="max-h-[60dvh] divide-y overflow-y-auto rounded-xl border">
          {saved.data.map((query) => (
            <li key={query.id}>
              <button
                type="button"
                disabled={pending}
                onClick={() => submit(async () => onAdded(await addReport(dashboard.id, { saved_query_id: query.id })))}
                className="block w-full px-3 py-2.5 text-left transition-colors outline-none hover:bg-muted focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-inset disabled:opacity-60"
              >
                <span className="line-clamp-2 font-medium break-words">{query.question}</span>
                <span className="mt-0.5 block text-muted-foreground">
                  {chartTypeLabel(query.chart_spec)} · updated {timeAgo(query.updated_at)}
                </span>
              </button>
            </li>
          ))}
        </ul>
      )}
      {problem && (
        <p role="alert" className="break-words text-destructive">
          {problem}
        </p>
      )}
    </>
  );
}

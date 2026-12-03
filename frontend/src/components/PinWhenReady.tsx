"use client";

import { useMutation, useQuery } from "@tanstack/react-query";
import { LayoutDashboard } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useRef } from "react";

import { Button } from "@/components/ui/button";
import { apiFetch } from "@/lib/api";
import type { TurnView } from "@/lib/events";
import { readyToPin, type PinIntent } from "@/lib/pinFlow";
import type { ConversationStatus, DashboardView } from "@/lib/types";
import { useAddReport, useReplaceReport } from "@/lib/useAddReport";

/**
 * For a question that was asked on a dashboard: says so, adds the answer there or puts it in the report it was asked
 * for once it is ready, and goes back.
 * It follows the latest turn, so after an answer with nothing to pin, asking again works.
 */
export function PinWhenReady({
  intent,
  conversationId,
  status,
  turn,
}: {
  intent: PinIntent;
  conversationId: string;
  status: ConversationStatus;
  turn: TurnView | undefined;
}) {
  const router = useRouter();
  const addReport = useAddReport();
  const replaceReport = useReplaceReport();
  const { dashboardId } = intent;
  const dashboard = useQuery({
    queryKey: ["dashboard", dashboardId],
    queryFn: () => apiFetch<DashboardView>(`/dashboards/${dashboardId}`),
  });
  const { mutate, error, isSuccess } = useMutation({
    mutationFn: (turn: number) => {
      const answer = { conversation_id: conversationId, turn };
      return intent.kind === "pin"
        ? addReport(dashboardId, answer)
        : replaceReport(dashboardId, intent.reportId, answer);
    },
  });
  const ready = readyToPin({ status, answer: turn?.answer });
  const answered = ready === "pin" ? turn?.turn : undefined;

  function pin(answered: number) {
    // Not called once the user has left this page. It takes this page's place, so Back doesn't pin the answer again.
    mutate(answered, { onSuccess: (url) => router.replace(url) });
  }

  // Effects can run twice, and a turn's answer goes on the dashboard once. A follow-up after that is just a follow-up.
  const pinned = useRef<number>(undefined);
  useEffect(() => {
    if (answered !== undefined && !isSuccess && pinned.current !== answered) {
      pinned.current = answered;
      pin(answered);
    }
  });

  const name = dashboard.data ? `“${dashboard.data.name}”` : "your dashboard";
  const replacing = intent.kind === "replace";
  const report = replacing && dashboard.data?.reports.find((r) => r.id === intent.reportId);
  const reportName = report ? `the report “${report.name}”` : "the report";
  const linkTo = (text: string) => (
    <Link href={`/dashboards/${dashboardId}`} className="font-medium text-primary underline underline-offset-4">
      {text}
    </Link>
  );

  function note() {
    if (isSuccess) {
      return (
        <p>
          Select AI {replacing ? `used the answer for ${reportName} on` : "added the answer to"} {linkTo(name)}.
        </p>
      );
    }
    if (ready === "wait") {
      return (
        <p>
          Select AI will {replacing ? `use this answer for ${reportName}` : `add this answer to ${name}`} when it&rsquo;s
          ready. Keep this page open until then.
        </p>
      );
    }
    if (answered === undefined) {
      return <p>This answer has nothing to {replacing ? "show in the report" : "pin"}. Ask again, or {linkTo("go back to the dashboard")}.</p>;
    }
    if (!error) {
      return <p>{replacing ? `Putting this answer in ${reportName}` : `Adding this answer to ${name}`}…</p>;
    }
    return (
      <>
        <p className="text-destructive">{error.message}</p>
        <Button variant="outline" size="sm" onClick={() => pin(answered)}>
          Try again
        </Button>
        {linkTo("Go back to the dashboard")}
      </>
    );
  }

  return (
    <div className="border-b border-primary/20 bg-primary/5">
      <div role="status" className="mx-auto flex max-w-6xl gap-3 px-6 py-2 text-sm">
        <LayoutDashboard aria-hidden className="mt-0.5 size-4 shrink-0 text-primary" />
        <div className="flex min-w-0 flex-wrap items-center gap-x-3 gap-y-1">{note()}</div>
      </div>
    </div>
  );
}

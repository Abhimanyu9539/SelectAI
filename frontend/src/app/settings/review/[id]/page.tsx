"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, BookOpen } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { Suspense, use } from "react";

import { FeedbackMeta } from "@/components/FeedbackMeta";
import { PromoteButton } from "@/components/PromoteButton";
import { TraceView } from "@/components/TraceView";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button, buttonVariants } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { apiFetch } from "@/lib/api";
import type { Connection, FeedbackDetail } from "@/lib/types";
import { useSubmit } from "@/lib/useSubmit";

export default function ReviewPage({ params }: PageProps<"/settings/review/[id]">) {
  return (
    <section className="space-y-6">
      <Link
        href="/settings/review"
        className="flex w-fit items-center gap-1.5 text-sm font-medium text-primary underline-offset-4 hover:underline"
      >
        <ArrowLeft aria-hidden className="size-4" />
        Review queue
      </Link>
      {/* The id is only known per request, so the page shell prerenders this fallback. */}
      <Suspense fallback={<Loading />}>
        <ReviewById params={params} />
      </Suspense>
    </section>
  );
}

function Loading() {
  return <p className="text-muted-foreground">Loading the feedback…</p>;
}

function ReviewById({ params }: Pick<PageProps<"/settings/review/[id]">, "params">) {
  const { id } = use(params);
  const feedback = useQuery({
    queryKey: ["feedback", id],
    queryFn: () => apiFetch<FeedbackDetail>(`/feedback/${id}`),
  });
  const connections = useQuery({
    queryKey: ["connections"],
    queryFn: () => apiFetch<Connection[]>("/connections"),
  });

  if (feedback.isPending) {
    return <Loading />;
  }
  if (feedback.isError) {
    return (
      <Alert variant="destructive">
        <AlertDescription>{feedback.error.message}</AlertDescription>
      </Alert>
    );
  }

  const { question, comment, answer, resolved, connection_id, turn, trace } = feedback.data;
  return (
    <>
      <div className="space-y-2">
        <h2 className="font-heading text-2xl font-semibold break-words">{question}</h2>
        <FeedbackMeta
          feedback={feedback.data}
          database={connections.data?.find((c) => c.id === connection_id)?.name ?? connection_id}
        />
      </div>

      <dl className="space-y-4 rounded-2xl border bg-card p-4 shadow-sm sm:p-5">
        <div>
          <dt className="text-sm font-medium text-muted-foreground">Comment</dt>
          <dd className="mt-1 break-words whitespace-pre-wrap">{comment ?? "No comment."}</dd>
        </div>
        <div>
          <dt className="text-sm font-medium text-muted-foreground">Answer</dt>
          <dd className="mt-1 leading-7 break-words whitespace-pre-wrap">{answer?.answer.answer}</dd>
        </div>
        {resolved && (
          <div>
            <dt className="text-sm font-medium text-muted-foreground">Resolved by {resolved.by}</dt>
            <dd className="mt-1 break-words whitespace-pre-wrap">{resolved.note || "No note."}</dd>
          </div>
        )}
      </dl>

      {!resolved && <ResolveForm id={id} />}
      <div className="flex flex-wrap items-center gap-3">
        <Link
          href={`/settings/glossary?connection=${encodeURIComponent(connection_id)}`}
          className={buttonVariants({ variant: "outline", className: "bg-card" })}
        >
          <BookOpen aria-hidden data-icon="inline-start" />
          Add glossary term
        </Link>
        <PromoteButton
          url={`/verified-examples/from-feedback/${id}`}
          connectionId={connection_id}
          // The rated answer's own SQL: the trace's latest run can be a check, or belong to another question.
          start={{ question, sql: answer?.query?.sql ?? "" }}
        />
      </div>

      <TraceView trace={trace} ratedTurn={turn} />
    </>
  );
}

function ResolveForm({ id }: { id: string }) {
  const router = useRouter();
  const queryClient = useQueryClient();
  const { pending, error, submit } = useSubmit();

  function resolve(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const resolution = new FormData(event.currentTarget).get("resolution");
    submit(async () => {
      await apiFetch(`/feedback/${id}/resolve`, { method: "POST", body: JSON.stringify({ resolution }) });
      await queryClient.invalidateQueries({ queryKey: ["feedback"] });
      router.push("/settings/review");
    });
  }

  return (
    <form onSubmit={resolve} className="space-y-2 text-sm">
      <label className="flex flex-col gap-1.5 font-medium">
        Note (optional)
        <Textarea name="resolution" maxLength={1000} placeholder="What you found or changed" className="bg-card" />
      </label>
      {error && (
        <p role="alert" className="text-destructive">
          {error}
        </p>
      )}
      <Button type="submit" disabled={pending}>
        Resolve
      </Button>
    </form>
  );
}

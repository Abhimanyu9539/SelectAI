"use client";

import { Dialog as DialogPrimitive } from "@base-ui/react/dialog";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { MessageSquare, Trash2, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";

import { Avatar } from "@/components/Avatar";
import { DeleteDialog } from "@/components/DeleteDialog";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogClose,
  DialogDescription,
  DialogOverlay,
  DialogPortal,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog";
import { Textarea } from "@/components/ui/textarea";
import { apiFetch } from "@/lib/api";
import { timeAgo } from "@/lib/format";
import type { ReportComment, ReportView } from "@/lib/types";
import { useSubmit } from "@/lib/useSubmit";

/** The longest comment the API takes. */
const MAX_COMMENT = 2000;

/** The comment icon on a report's card, and the panel at the side of the page with its comments. */
export function CommentsPanel({ dashboardId, report }: { dashboardId: string; report: ReportView }) {
  // Here and not in the panel, so closing it keeps a comment that isn't posted yet.
  const [draft, setDraft] = useState("");
  const count = report.comment_count;
  const label = `Comments on ${report.name}${count > 0 ? ` (${count})` : ""}`;

  return (
    <Dialog>
      <DialogTrigger render={<Button variant="ghost" size="sm" aria-label={label} title="Comments" className="px-1.5" />}>
        <MessageSquare aria-hidden className="size-4" />
        {count > 0 && count}
      </DialogTrigger>
      <DialogPortal>
        {/* Not blurred: the report is what the comments are about. */}
        <DialogOverlay className="supports-backdrop-filter:backdrop-blur-none" />
        <DialogPrimitive.Popup className="fixed inset-y-0 right-0 z-50 flex w-full max-w-md flex-col bg-popover text-sm text-popover-foreground shadow-xl ring-1 ring-foreground/10 duration-150 outline-none data-open:animate-in data-open:slide-in-from-right data-closed:animate-out data-closed:slide-out-to-right">
          <header className="flex items-start gap-3 border-b px-4 py-3">
            <div className="min-w-0 flex-1">
              <DialogTitle>Comments</DialogTitle>
              <DialogDescription className="mt-1 truncate" title={report.name}>
                {report.name}
              </DialogDescription>
            </div>
            <DialogClose render={<Button variant="ghost" size="icon-sm" aria-label="Close" />}>
              <X aria-hidden />
            </DialogClose>
          </header>
          <Comments dashboardId={dashboardId} reportId={report.id} draft={draft} setDraft={setDraft} />
        </DialogPrimitive.Popup>
      </DialogPortal>
    </Dialog>
  );
}

function Comments({
  dashboardId,
  reportId,
  draft,
  setDraft,
}: {
  dashboardId: string;
  reportId: string;
  draft: string;
  setDraft: (draft: string) => void;
}) {
  const queryClient = useQueryClient();
  const { pending, error, submit } = useSubmit();
  const [deleting, setDeleting] = useState<ReportComment | null>(null);
  const url = `/reports/${reportId}/comments`;
  const comments = useQuery({ queryKey: ["comments", reportId], queryFn: () => apiFetch<ReportComment[]>(url) });

  // The newest is last, so it opens there, and goes there again after a post.
  const end = useRef<HTMLDivElement>(null);
  const count = comments.data?.length;
  useEffect(() => {
    end.current?.scrollIntoView({ block: "nearest" });
  }, [count]);

  /** Gets the comments again, and the dashboard for the count on the card. */
  async function reload() {
    const changed = [["comments", reportId], ["dashboard", dashboardId]];
    await Promise.all(changed.map((queryKey) => queryClient.invalidateQueries({ queryKey })));
  }

  function post(event: React.FormEvent) {
    event.preventDefault();
    submit(async () => {
      await apiFetch(url, { method: "POST", body: JSON.stringify({ body: draft }) });
      setDraft("");
      await reload();
    });
  }

  const length = draft.trim().length;

  return (
    <>
      <div className="min-h-0 flex-1 overflow-y-auto px-4 py-3">
        {comments.data === undefined ? (
          <p role={comments.error ? "alert" : undefined} className={comments.error ? "text-destructive" : "text-muted-foreground"}>
            {comments.error?.message ?? "Loading the comments…"}
          </p>
        ) : comments.data.length === 0 ? (
          <p className="text-muted-foreground">No comments yet. Everyone who can see this dashboard can read them.</p>
        ) : (
          <ul aria-label="Comments" className="space-y-5">
            {comments.data.map((comment) => (
              <li key={comment.id} className="flex gap-3">
                <Avatar name={comment.user_name} className="size-8" />
                <div className="min-w-0 flex-1">
                  <div className="flex min-h-7 items-center gap-2">
                    <span className="truncate font-medium">{comment.user_name}</span>
                    <time
                      dateTime={comment.created_at}
                      title={new Date(comment.created_at).toLocaleString()}
                      className="shrink-0 text-muted-foreground"
                    >
                      {timeAgo(comment.created_at)}
                    </time>
                    {comment.can_delete && (
                      <Button
                        variant="ghost"
                        size="icon-sm"
                        aria-label={`Delete the comment by ${comment.user_name}`}
                        title="Delete"
                        className="ml-auto text-muted-foreground"
                        onClick={() => setDeleting(comment)}
                      >
                        <Trash2 aria-hidden />
                      </Button>
                    )}
                  </div>
                  <p className="break-words whitespace-pre-wrap">{comment.body}</p>
                </div>
              </li>
            ))}
          </ul>
        )}
        <div ref={end} className="scroll-mb-3" />
      </div>

      <form onSubmit={post} className="space-y-2 border-t p-4">
        <Textarea
          aria-label="New comment"
          placeholder="Write a comment"
          value={draft}
          onChange={(event) => setDraft(event.target.value)}
          className="max-h-40"
        />
        {error && (
          <p role="alert" className="text-destructive">
            {error}
          </p>
        )}
        <div className="flex items-center justify-end gap-3">
          {length > MAX_COMMENT && (
            <p role="status" className="text-destructive">
              {length.toLocaleString()} of at most {MAX_COMMENT.toLocaleString()} characters
            </p>
          )}
          <Button type="submit" disabled={pending || length === 0 || length > MAX_COMMENT}>
            Post
          </Button>
        </div>
      </form>

      <DeleteDialog
        url={deleting && `/comments/${deleting.id}`}
        title="Delete this comment?"
        onDeleted={reload}
        onClose={() => setDeleting(null)}
      >
        {deleting?.mine ? "Your comment" : `The comment by ${deleting?.user_name}`} will be deleted for everyone. This
        can&rsquo;t be undone.
      </DeleteDialog>
    </>
  );
}

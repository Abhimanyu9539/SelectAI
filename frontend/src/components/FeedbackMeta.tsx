import { Database, ThumbsDown, ThumbsUp } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { timeAgo } from "@/lib/format";
import type { Feedback } from "@/lib/types";

/** One line on a rated answer: the rating, who gave it, the database, and when. */
export function FeedbackMeta({ feedback, database }: { feedback: Feedback; database: string }) {
  const up = feedback.rating === "up";
  const Icon = up ? ThumbsUp : ThumbsDown;
  return (
    <p className="flex flex-wrap items-center gap-2 text-sm text-muted-foreground">
      <Icon role="img" aria-label={up ? "Thumbs up" : "Thumbs down"} className="size-4" />
      <span>{feedback.user_name}</span>
      <Badge variant="outline" className="font-mono">
        <Database aria-hidden />
        {database}
      </Badge>
      {feedback.status === "resolved" && <Badge variant="secondary">Resolved</Badge>}
      <time dateTime={feedback.created_at} title={new Date(feedback.created_at).toLocaleString()}>
        {timeAgo(feedback.created_at)}
      </time>
    </p>
  );
}

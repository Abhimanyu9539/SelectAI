import { Download } from "lucide-react";

import { buttonVariants } from "@/components/ui/button";
import { ownResultUrl, type ResultUrl } from "@/lib/api";

/** Downloads the rows behind an answer as a CSV file. Nothing to download without a result.
 *  quiet: for a row of small buttons, without the frame, and on a phone without the words. */
export function ExportCsvButton({
  resultId,
  resultUrl,
  quiet = false,
}: {
  resultId: string | null;
  resultUrl?: ResultUrl;
  quiet?: boolean;
}) {
  if (!resultId) {
    return null;
  }
  const url = resultUrl ?? ownResultUrl(resultId);
  return (
    <a href={`/api${url("csv")}`} download className={buttonVariants({ variant: quiet ? "ghost" : "outline" })}>
      <Download aria-hidden data-icon="inline-start" />
      <span className={quiet ? "max-sm:sr-only" : undefined}>Export CSV</span>
    </a>
  );
}

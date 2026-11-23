import { Download } from "lucide-react";

import { buttonVariants } from "@/components/ui/button";
import { ownResultUrl, type ResultUrl } from "@/lib/api";

/** Downloads the rows behind an answer as a CSV file. Nothing to download without a result. */
export function ExportCsvButton({ resultId, resultUrl }: { resultId: string | null; resultUrl?: ResultUrl }) {
  if (!resultId) {
    return null;
  }
  const url = resultUrl ?? ownResultUrl(resultId);
  return (
    <a href={`/api${url("csv")}`} download className={buttonVariants({ variant: "outline" })}>
      <Download aria-hidden data-icon="inline-start" />
      Export CSV
    </a>
  );
}

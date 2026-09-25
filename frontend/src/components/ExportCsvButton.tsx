import { Download } from "lucide-react";

import { buttonVariants } from "@/components/ui/button";

/** Downloads the rows behind an answer as a CSV file. Nothing to download without a result. */
export function ExportCsvButton({ resultId }: { resultId: string | null }) {
  if (!resultId) {
    return null;
  }
  return (
    <a href={`/api/results/${resultId}?format=csv`} download className={buttonVariants({ variant: "outline" })}>
      <Download aria-hidden data-icon="inline-start" />
      Export CSV
    </a>
  );
}

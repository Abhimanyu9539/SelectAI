"use client";

import { useQueryClient } from "@tanstack/react-query";
import { Ellipsis, Pencil, SlidersHorizontal, Trash2 } from "lucide-react";
import { useState } from "react";

import { DeleteDialog } from "@/components/DeleteDialog";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogClose,
  DialogContent,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuRadioGroup,
  DropdownMenuRadioItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { Input } from "@/components/ui/input";
import type { ReportView } from "@/lib/types";
import { useChangeReport } from "@/lib/useChangeReport";
import { useSubmit } from "@/lib/useSubmit";

/** The ⋯ on a report's card, for the dashboard's owner. */
export function ReportMenu({
  dashboardId,
  report,
  onChartSettings,
}: {
  dashboardId: string;
  report: ReportView;
  /** Left out while there are no rows to draw a chart from. */
  onChartSettings?: () => void;
}) {
  const queryClient = useQueryClient();
  const changeReport = useChangeReport(dashboardId);
  const { pending, error, submit } = useSubmit();
  const [dialog, setDialog] = useState<"rename" | "remove" | null>(null);
  const close = () => setDialog(null);

  return (
    <>
      <DropdownMenu modal={false}>
        <DropdownMenuTrigger
          aria-label={`${report.name}, report menu`}
          render={<Button variant="ghost" size="icon-sm" title="More" />}
        >
          <Ellipsis aria-hidden />
        </DropdownMenuTrigger>
        <DropdownMenuContent align="end" className="w-64">
          <DropdownMenuItem onClick={() => setDialog("rename")}>
            <Pencil aria-hidden />
            Rename
          </DropdownMenuItem>
          <DropdownMenuItem disabled={!onChartSettings} onClick={onChartSettings}>
            <SlidersHorizontal aria-hidden />
            Chart settings
          </DropdownMenuItem>
          <DropdownMenuSeparator />
          {/* The menu stays open for these, so the tick, or what went wrong, can be seen. */}
          <DropdownMenuRadioGroup
            aria-label="When it refreshes"
            value={report.refresh_mode}
            onValueChange={(refresh_mode) => submit(() => changeReport(report.id, { refresh_mode }))}
          >
            <DropdownMenuRadioItem value="with_dashboard" disabled={pending}>
              Refresh with the dashboard
            </DropdownMenuRadioItem>
            <DropdownMenuRadioItem value="manual" disabled={pending}>
              Only when refreshed by hand
            </DropdownMenuRadioItem>
          </DropdownMenuRadioGroup>
          {error && (
            <p role="alert" className="px-1.5 py-1 text-sm text-destructive">
              {error}
            </p>
          )}
          <DropdownMenuSeparator />
          <DropdownMenuItem variant="destructive" onClick={() => setDialog("remove")}>
            <Trash2 aria-hidden />
            Remove
          </DropdownMenuItem>
        </DropdownMenuContent>
      </DropdownMenu>

      <Dialog open={dialog === "rename"} onOpenChange={(open) => !open && close()}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Rename this report</DialogTitle>
          </DialogHeader>
          <RenameForm
            name={report.name}
            onSave={async (name) => {
              await changeReport(report.id, { name });
              close();
            }}
          />
        </DialogContent>
      </Dialog>
      <DeleteDialog
        url={dialog === "remove" ? `/reports/${report.id}` : null}
        title="Remove this report?"
        action="Remove"
        onDeleted={() => queryClient.invalidateQueries({ queryKey: ["dashboard", dashboardId] })}
        onClose={close}
      >
        Remove &ldquo;{report.name}&rdquo; from this dashboard? The saved query stays.
      </DeleteDialog>
    </>
  );
}

function RenameForm({ name, onSave }: { name: string; onSave: (name: string) => Promise<void> }) {
  const { pending, error, submit } = useSubmit();
  const [text, setText] = useState(name);

  return (
    <form
      className="grid gap-4"
      onSubmit={(event) => {
        event.preventDefault();
        submit(() => onSave(text));
      }}
    >
      <Input aria-label="Name" value={text} maxLength={80} autoComplete="off" onChange={(event) => setText(event.target.value)} />
      {error && (
        <p role="alert" className="break-words text-destructive">
          {error}
        </p>
      )}
      <DialogFooter>
        <DialogClose render={<Button variant="outline" />}>Cancel</DialogClose>
        <Button type="submit" disabled={pending || !text.trim()}>
          Rename
        </Button>
      </DialogFooter>
    </form>
  );
}

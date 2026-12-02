"use client";

import type { ReactNode } from "react";

import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogClose,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { ApiError, apiFetch } from "@/lib/api";
import { useSubmit } from "@/lib/useSubmit";

/** Asks before it deletes what is at `url`, an API path. Open while there is one. */
export function DeleteDialog({
  url,
  title,
  action = "Delete",
  children,
  onDeleted,
  onClose,
}: {
  url: string | null;
  title: string;
  /** What the button says. */
  action?: string;
  /** What goes, and what that changes. */
  children: ReactNode;
  onDeleted: () => Promise<void>;
  onClose: () => void;
}) {
  return (
    <Dialog open={url !== null} onOpenChange={(open) => !open && onClose()}>
      <DialogContent>
        {url && (
          <>
            <DialogHeader>
              <DialogTitle>{title}</DialogTitle>
              <DialogDescription>{children}</DialogDescription>
            </DialogHeader>
            <Confirm
              url={url}
              action={action}
              onDeleted={async () => {
                await onDeleted();
                onClose();
              }}
            />
          </>
        )}
      </DialogContent>
    </Dialog>
  );
}

function Confirm({ url, action, onDeleted }: { url: string; action: string; onDeleted: () => Promise<void> }) {
  const { pending, error, submit } = useSubmit();

  async function remove() {
    try {
      await apiFetch(url, { method: "DELETE" });
    } catch (e) {
      // Already gone (deleted in another tab): that's what the user wanted.
      if (!(e instanceof ApiError && e.status === 404)) {
        throw e;
      }
    }
    await onDeleted();
  }

  return (
    <>
      {error && (
        <p role="alert" className="text-destructive">
          {error}
        </p>
      )}
      <DialogFooter>
        <DialogClose render={<Button variant="outline" />}>Cancel</DialogClose>
        <Button variant="destructive" disabled={pending} onClick={() => submit(remove)}>
          {action}
        </Button>
      </DialogFooter>
    </>
  );
}

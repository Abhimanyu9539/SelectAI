"use client";

import { useQueryClient } from "@tanstack/react-query";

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
import type { SavedQuery } from "@/lib/types";
import { useSubmit } from "@/lib/useSubmit";

/** Asks before it deletes `saved`. Open while there is one. */
export function DeleteSavedQueryDialog({
  saved,
  onClose,
  onDeleted,
}: {
  saved: SavedQuery | null;
  onClose: () => void;
  onDeleted: () => void;
}) {
  return (
    <Dialog open={saved !== null} onOpenChange={(open) => !open && onClose()}>
      <DialogContent>{saved && <Confirm saved={saved} onDeleted={onDeleted} />}</DialogContent>
    </Dialog>
  );
}

function Confirm({ saved, onDeleted }: { saved: SavedQuery; onDeleted: () => void }) {
  const queryClient = useQueryClient();
  const { pending, error, submit } = useSubmit();

  async function remove() {
    try {
      await apiFetch(`/saved-queries/${saved.id}`, { method: "DELETE" });
    } catch (e) {
      // Already gone (deleted in another tab): that's what the user wanted.
      if (!(e instanceof ApiError && e.status === 404)) {
        throw e;
      }
    }
    onDeleted();
    await queryClient.invalidateQueries({ queryKey: ["saved-queries"] });
  }

  return (
    <>
      <DialogHeader>
        <DialogTitle>Delete this saved query?</DialogTitle>
        <DialogDescription>
          &ldquo;{saved.question}&rdquo; will be deleted. This can&rsquo;t be undone. The answer it came from stays in your
          history.
        </DialogDescription>
      </DialogHeader>
      {error && (
        <p role="alert" className="text-sm text-destructive">
          {error}
        </p>
      )}
      <DialogFooter>
        <DialogClose render={<Button variant="outline" />}>Cancel</DialogClose>
        <Button variant="destructive" disabled={pending} onClick={() => submit(remove)}>
          {pending ? "Deleting…" : "Delete"}
        </Button>
      </DialogFooter>
    </>
  );
}

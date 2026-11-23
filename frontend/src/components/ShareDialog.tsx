"use client";

import { Check, Copy } from "lucide-react";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { apiFetch } from "@/lib/api";
import { useSubmit } from "@/lib/useSubmit";

/** The Share button and its dialog. Opening the dialog turns the link on, or shows the one that is on already. */
export function ShareDialog({ conversationId }: { conversationId: string }) {
  const [link, setLink] = useState<string | null>(null);
  const [turnedOff, setTurnedOff] = useState(false);
  const [copy, setCopy] = useState<"idle" | "copied" | "failed">("idle");
  const { pending, error, submit } = useSubmit();
  const endpoint = `/conversations/${conversationId}/share`;

  function turnOn() {
    setLink(null);
    setTurnedOff(false);
    setCopy("idle");
    submit(async () => {
      const { path } = await apiFetch<{ path: string }>(endpoint, { method: "POST" });
      setLink(window.location.origin + path);
    });
  }

  function turnOff() {
    submit(async () => {
      await apiFetch(endpoint, { method: "DELETE" });
      setLink(null);
      setTurnedOff(true);
    });
  }

  async function copyLink(text: string) {
    try {
      // Without https, a browser has no clipboard to write to, and this throws too.
      await navigator.clipboard.writeText(text);
      setCopy("copied");
      setTimeout(() => setCopy("idle"), 2000);
    } catch {
      setCopy("failed");
    }
  }

  return (
    <Dialog onOpenChange={(open) => open && turnOn()}>
      <DialogTrigger render={<Button variant="outline" />}>Share</DialogTrigger>
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle>Share this conversation</DialogTitle>
          <DialogDescription>
            {turnedOff
              ? "The link is off and no longer opens. Share again to make a new one."
              : "Anyone who can sign in and see this data can open the link. Questions you ask here later show up too."}
          </DialogDescription>
        </DialogHeader>
        {link && (
          <div className="flex gap-2">
            <Input readOnly aria-label="Link" value={link} onFocus={(event) => event.target.select()} />
            <Button onClick={() => copyLink(link)}>
              {copy === "copied" ? <Check aria-hidden data-icon="inline-start" /> : <Copy aria-hidden data-icon="inline-start" />}
              <span aria-live="polite">{copy === "copied" ? "Copied" : "Copy link"}</span>
            </Button>
          </div>
        )}
        {!link && pending && <p className="text-muted-foreground">Making the link…</p>}
        {copy === "failed" && (
          <p role="alert" className="text-destructive">
            Your browser blocked copying; select the link and copy it.
          </p>
        )}
        {error && (
          <p role="alert" className="text-destructive">
            {error}
          </p>
        )}
        {link && (
          <DialogFooter>
            <Button variant="outline" disabled={pending} onClick={turnOff}>
              Turn off link
            </Button>
          </DialogFooter>
        )}
      </DialogContent>
    </Dialog>
  );
}

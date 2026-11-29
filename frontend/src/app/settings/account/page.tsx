"use client";

import { useState } from "react";

import { Avatar } from "@/components/Avatar";
import { RoleBadge } from "@/components/RoleBadge";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { apiFetch, useMe } from "@/lib/api";
import { useSubmit } from "@/lib/useSubmit";

export default function AccountPage() {
  const me = useMe();
  const { pending, error, submit } = useSubmit();
  const [changed, setChanged] = useState(false);

  function changePassword(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const element = event.currentTarget;
    const form = new FormData(element);
    setChanged(false);
    submit(async () => {
      if (form.get("new") !== form.get("repeat")) {
        throw new Error("The new passwords don't match.");
      }
      await apiFetch("/auth/password", {
        method: "POST",
        body: JSON.stringify({ current_password: form.get("current"), new_password: form.get("new") }),
      });
      element.reset();
      setChanged(true);
    });
  }

  return (
    <section>
      <h2 className="font-heading text-2xl font-semibold">My account</h2>
      {me.data && (
        <div className="mt-4 flex max-w-md items-center gap-4 rounded-2xl border bg-card p-5 shadow-sm">
          <Avatar name={me.data.name} className="size-12 text-base" />
          <div className="min-w-0 flex-1">
            <p className="flex items-center gap-2 font-semibold">
              <span className="truncate">{me.data.name}</span>
              <RoleBadge role={me.data.role} />
            </p>
            <p className="mt-0.5 truncate text-sm text-muted-foreground">{me.data.email}</p>
          </div>
        </div>
      )}
      <form onSubmit={changePassword} className="mt-4 max-w-md space-y-4 rounded-2xl border bg-card p-5 shadow-sm">
        <h3 className="font-semibold">Change password</h3>
        <label className="flex flex-col gap-1.5 text-sm font-medium">
          Current password
          <Input name="current" type="password" autoComplete="current-password" required className="h-10" />
        </label>
        <label className="flex flex-col gap-1.5 text-sm font-medium">
          New password
          <Input name="new" type="password" autoComplete="new-password" required className="h-10" />
          <span className="font-normal text-muted-foreground">At least 10 characters.</span>
        </label>
        <label className="flex flex-col gap-1.5 text-sm font-medium">
          Repeat the new password
          <Input name="repeat" type="password" autoComplete="new-password" required className="h-10" />
        </label>
        {error && (
          <Alert variant="destructive">
            <AlertDescription>{error}</AlertDescription>
          </Alert>
        )}
        {changed && (
          <p role="status" className="text-sm text-emerald-700">
            Your password is changed.
          </p>
        )}
        <Button type="submit" size="lg" disabled={pending}>
          {pending ? "Changing…" : "Change password"}
        </Button>
      </form>
    </section>
  );
}

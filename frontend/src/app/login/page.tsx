"use client";

import { useQueryClient } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { LogoMark } from "@/components/LogoMark";
import { SqlFlowGraphic } from "@/components/SqlFlowGraphic";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { ApiError, apiFetch } from "@/lib/api";
import { safeNextPath } from "@/lib/nextPath";
import type { User } from "@/lib/types";

export default function LoginPage() {
  const router = useRouter();
  const queryClient = useQueryClient();
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);

  async function signIn(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setPending(true);
    setError(null);
    try {
      const user = await apiFetch<User>("/auth/login", {
        method: "POST",
        body: JSON.stringify({ email: form.get("email"), password: form.get("password") }),
      });
      queryClient.setQueryData(["me"], user);
      router.push(safeNextPath(new URLSearchParams(window.location.search).get("next")));
    } catch (err) {
      setError(signInError(err));
      setPending(false);
    }
  }

  return (
    <main className="grid flex-1 lg:grid-cols-2">
      <section className="flex items-center justify-center px-6 py-16 lg:py-8">
        <div className="w-full max-w-sm">
          <div className="mb-8 flex flex-col items-start gap-4">
            <LogoMark className="size-11 text-base" />
            <h1 className="font-heading text-3xl font-semibold">Sign in to Select AI</h1>
            <p className="text-muted-foreground">
              Ask about your data in plain English. Select AI writes the SQL, runs it read-only and
              answers with a table and a chart.
            </p>
          </div>
          <Card>
            <CardContent>
              <form onSubmit={signIn} className="flex flex-col gap-4">
                <label className="flex flex-col gap-1.5 text-sm font-medium">
                  Email
                  <Input name="email" type="email" autoComplete="username" required autoFocus className="h-10" />
                </label>
                <label className="flex flex-col gap-1.5 text-sm font-medium">
                  Password
                  <Input name="password" type="password" autoComplete="current-password" required className="h-10" />
                </label>
                {error && (
                  <Alert variant="destructive">
                    <AlertDescription>{error}</AlertDescription>
                  </Alert>
                )}
                <Button type="submit" disabled={pending} className="mt-2 h-10">
                  {pending ? "Signing in…" : "Sign in"}
                </Button>
              </form>
            </CardContent>
          </Card>
          <p className="mt-6 text-sm text-muted-foreground">No account yet? Ask your admin to create one.</p>
        </div>
      </section>
      <aside
        aria-label="How Select AI works"
        className="flex items-center justify-center bg-slate-900 px-6 py-12 lg:px-12 lg:py-8"
      >
        <SqlFlowGraphic />
      </aside>
    </main>
  );
}

function signInError(err: unknown): string {
  if (err instanceof ApiError) {
    return err.status === 401 ? "Wrong email or password." : err.detail;
  }
  return "Can't reach Select AI. Check that the API is running, then try again.";
}

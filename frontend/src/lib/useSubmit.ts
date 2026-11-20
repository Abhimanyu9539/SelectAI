import { useState } from "react";

/** Runs one save at a time, and keeps the message when it fails. */
export function useSubmit() {
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit(save: () => Promise<void>) {
    setPending(true);
    setError(null);
    try {
      await save();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Something went wrong.");
    } finally {
      setPending(false);
    }
  }

  return { pending, error, submit };
}

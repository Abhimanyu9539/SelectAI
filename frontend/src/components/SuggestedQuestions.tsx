import { ArrowUpRight } from "lucide-react";

type Props = {
  suggestions: string[];
  onPick: (question: string) => void;
  disabled: boolean;
};

/** The picked database's example questions. Clicking one asks it. */
export function SuggestedQuestions({ suggestions, onPick, disabled }: Props) {
  if (suggestions.length === 0) {
    return null;
  }
  return (
    <section className="mt-10">
      <h2 className="text-sm font-semibold text-muted-foreground">Try one of these</h2>
      <ul className="mt-3 grid gap-3 sm:grid-cols-2">
        {suggestions.map((question) => (
          <li key={question}>
            <button
              type="button"
              onClick={() => onPick(question)}
              disabled={disabled}
              className="group flex h-full w-full items-start justify-between gap-4 rounded-xl border bg-card px-5 py-4 text-left shadow-sm transition-[border-color,box-shadow] outline-none hover:border-primary/50 hover:shadow-md focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/30 disabled:opacity-60"
            >
              {question}
              <ArrowUpRight
                aria-hidden
                className="mt-1 size-4 shrink-0 text-muted-foreground transition-colors group-hover:text-primary"
              />
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
}

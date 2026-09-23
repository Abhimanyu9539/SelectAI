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
              className="h-full w-full rounded-xl border bg-card px-5 py-4 text-left transition-colors outline-none hover:border-primary/40 hover:bg-primary/5 focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/30 disabled:opacity-60"
            >
              {question}
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
}

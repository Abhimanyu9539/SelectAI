import { ArrowDown, MessageSquareText, ShieldCheck } from "lucide-react";

// An illustration of what Select AI does, for the sign-in page. The SQL uses real PLANT_DB tables;
// the numbers are made up.

const QUESTION = "Which mill had the most downtime in the last 7 days?";

const SQL = [
  "SELECT m.name, SUM(d.duration_min) / 60.0 AS hours",
  "FROM downtime_events d",
  "JOIN mills m USING (mill_id)",
  "WHERE d.start_time >= CURRENT_DATE - 7",
  "GROUP BY m.name ORDER BY hours DESC;",
];

const ROWS = [
  { mill: "Mill 3", hours: 14.2 },
  { mill: "Mill 1", hours: 9.6 },
  { mill: "Mill 2", hours: 6.1 },
];

const TOKENS = /(\b(?:SELECT|AS|SUM|FROM|JOIN|USING|WHERE|CURRENT_DATE|GROUP|ORDER|BY|DESC)\b|\b\d+(?:\.\d+)?\b)/;

/** Colours SQL keywords and numbers. split() with a capture group puts the matches at odd indexes. */
function highlight(line: string) {
  return line.split(TOKENS).map((part, i) => {
    if (i % 2 === 0) {
      return part;
    }
    return (
      <span key={i} className={/^\d/.test(part) ? "text-amber-300" : "text-sky-300"}>
        {part}
      </span>
    );
  });
}

// The one animation on the page: the three steps appear in order. Skipped when the user asks for less motion.
const RISE = "motion-safe:animate-[rise-in_0.5s_ease-out_both]";

export function SqlFlowGraphic() {
  const top = ROWS[0].hours;
  return (
    <div className="w-full max-w-md">
      <ol className="flex flex-col">
        <li className={RISE}>
          <p className="mb-1.5 text-sm text-slate-400">You ask</p>
          <div className="flex items-start gap-3 rounded-xl border border-slate-700 bg-slate-800 px-4 py-3 text-white">
            <MessageSquareText aria-hidden className="mt-0.5 size-4 shrink-0 text-sky-300" />
            {QUESTION}
          </div>
        </li>

        <li className={RISE} style={{ animationDelay: "200ms" }}>
          <Connector />
          <p className="mb-1.5 text-sm text-slate-400">Select AI writes</p>
          <div className="overflow-hidden rounded-xl border border-slate-700 bg-slate-950">
            <div className="flex items-center justify-between border-b border-slate-800 px-4 py-2 text-xs">
              <span className="text-slate-400">Your database</span>
              <span className="flex items-center gap-1.5 text-emerald-300">
                <ShieldCheck aria-hidden className="size-3.5" />
                Read-only
              </span>
            </div>
            <pre className="overflow-x-auto px-4 py-3 font-mono text-[0.8rem] leading-relaxed text-slate-200">
              <code>
                {SQL.map((line) => (
                  <span key={line} className="block">
                    {highlight(line)}
                  </span>
                ))}
              </code>
            </pre>
          </div>
        </li>

        <li className={RISE} style={{ animationDelay: "400ms" }}>
          <Connector />
          <p className="mb-1.5 text-sm text-slate-400">You get</p>
          <div className="rounded-xl border border-slate-700 bg-slate-800 px-4 py-3">
            <p className="text-white">
              Mill 3 had the most downtime: {top} hours in the last 7 days.
            </p>
            <dl className="mt-3 grid grid-cols-[auto_1fr_auto] items-center gap-x-3 gap-y-2 text-xs">
              {ROWS.map((row, i) => (
                <div key={row.mill} className="contents">
                  <dt className="text-slate-400">{row.mill}</dt>
                  <dd aria-hidden className="h-2 rounded-full bg-slate-700">
                    <div
                      className={i === 0 ? "h-full rounded-full bg-primary" : "h-full rounded-full bg-slate-500"}
                      style={{ width: `${(row.hours / top) * 100}%` }}
                    />
                  </dd>
                  <dd className="text-right font-mono text-slate-300">{row.hours} h</dd>
                </div>
              ))}
            </dl>
          </div>
        </li>
      </ol>
    </div>
  );
}

function Connector() {
  return (
    <div aria-hidden className="flex justify-center py-1.5 text-slate-600">
      <ArrowDown className="size-4" />
    </div>
  );
}

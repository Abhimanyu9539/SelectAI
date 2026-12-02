"use client";

import { ArrowUp, ChartArea, ChartColumn, ChartLine, Hash, LoaderCircle, Table2, X } from "lucide-react";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { withChosen } from "@/lib/access";
import { applyChange, specProblems, type SettingsChange } from "@/lib/chartSettings";
import type { ChartSpec, HighlightSpec, ResultColumn, SeriesSpec } from "@/lib/types";
import { useSubmit } from "@/lib/useSubmit";

const TYPES: { value: ChartSpec["type"]; label: string; Icon: typeof ChartLine }[] = [
  { value: "line", label: "Line", Icon: ChartLine },
  { value: "bar", label: "Bar", Icon: ChartColumn },
  { value: "area", label: "Area", Icon: ChartArea },
  { value: "kpi", label: "Number", Icon: Hash },
  { value: "table", label: "Table only", Icon: Table2 },
];
const RULES: Item<HighlightSpec["rule"]>[] = [
  { value: "lowest y", label: "Lowest" },
  { value: "highest y", label: "Highest" },
  { value: "last point", label: "Latest" },
];
const STYLES: Item<SeriesSpec["style"]>[] = [
  { value: "solid", label: "Solid" },
  { value: "dashed", label: "Dashed" },
];

/** Changes one chart. Every change goes to onChange, which redraws it; only Save and Reset send a request. */
export function ChartSettingsPanel({
  spec,
  columns,
  pick,
  describe,
  onCard = false,
  onChange,
  onSave,
  onReset,
  onClose,
}: {
  spec: ChartSpec;
  columns: ResultColumn[];
  /** The chart Select AI picked, or null when it picked none. */
  pick: ChartSpec | null;
  /** Asks Select AI for the change in words. Left out when this chart isn't the one it would change. */
  describe?: Describe;
  /** On a dashboard, a card shows its own name as the title, and Reset goes back to the saved query's chart. */
  onCard?: boolean;
  onChange: (spec: ChartSpec) => void;
  onSave: (spec: ChartSpec) => Promise<void>;
  /** Goes back to the chart it started with. Left out for a saved query, which keeps only its own chart. */
  onReset?: () => Promise<void>;
  onClose: () => void;
}) {
  const { pending, error, submit } = useSubmit();
  // The spec as it was last saved. Any change makes a new spec, so "Saved" goes away by itself.
  const [saved, setSaved] = useState<ChartSpec | null>(null);
  const problems = specProblems(spec, columns);
  const change = (c: SettingsChange) => onChange(applyChange(spec, c));

  function save(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    submit(async () => {
      await onSave(spec);
      setSaved(spec);
    });
  }

  const drawsAxes = spec.type !== "kpi" && spec.type !== "table";
  const names = columns.map((c) => ({ value: c.name, label: c.name }));

  return (
    <section aria-label="Chart settings" className="space-y-4 rounded-xl border bg-card p-4 text-sm">
      <div className="flex items-center justify-between gap-2">
        <h2 className="font-heading font-semibold">Chart settings</h2>
        <Button type="button" variant="ghost" size="icon-sm" aria-label="Close chart settings" onClick={onClose}>
          <X aria-hidden />
        </Button>
      </div>

      {describe && <DescribeChange {...describe} />}

      <form onSubmit={save} className="space-y-4">
        <fieldset>
          <legend className="mb-1.5 font-medium">Chart type</legend>
          <div className="grid grid-cols-3 gap-2">
            {TYPES.map(({ value, label, Icon }) => (
              <label
                key={value}
                className="flex cursor-pointer flex-col items-center gap-1 rounded-lg border py-2 text-xs font-medium transition-colors hover:bg-muted has-checked:border-primary has-checked:bg-primary/5 has-checked:text-primary has-focus-visible:ring-3 has-focus-visible:ring-ring/50"
              >
                <input
                  type="radio"
                  name="chart-type"
                  checked={spec.type === value}
                  onChange={() => change({ kind: "type", value })}
                  className="sr-only"
                />
                <Icon aria-hidden className="size-4" />
                {label}
              </label>
            ))}
          </div>
        </fieldset>

        {drawsAxes && <Picker label="X axis" items={names} value={spec.x} onPick={(value) => change({ kind: "x", value })} />}
        {spec.type !== "table" && <YColumns spec={spec} columns={columns} change={change} />}
        {drawsAxes && (
          <>
            <Picker
              label="Split by"
              items={[{ value: null, label: "None" }, ...names]}
              value={spec.split_by}
              onPick={(value) => change({ kind: "split", value })}
            />
            {!onCard && (
              <label className="flex flex-col gap-1.5 font-medium">
                Title
                <Input
                  value={spec.title}
                  onChange={(event) => change({ kind: "title", value: event.target.value })}
                  className="h-9"
                />
              </label>
            )}
          </>
        )}
        {spec.type !== "table" && (
          <label className="flex flex-col gap-1.5 font-medium">
            Unit
            <Input
              value={spec.y_unit ?? ""}
              placeholder="For example t or min"
              onChange={(event) => change({ kind: "unit", value: event.target.value || null })}
              className="h-9"
            />
          </label>
        )}
        {drawsAxes && <Highlight spec={spec} pick={pick} change={change} />}

        {/* Stays at the bottom while the settings scroll behind it. */}
        <div className="sticky bottom-0 -mx-4 space-y-2 border-t bg-card px-4 py-3">
          <Button type="submit" size="lg" className="w-full" disabled={pending || problems.length > 0}>
            Save
          </Button>
          {problems.length > 0 && (
            <ul aria-live="polite" className="space-y-1 text-destructive">
              {problems.map((problem) => (
                <li key={problem}>{problem}</li>
              ))}
            </ul>
          )}
          {error && (
            <p role="alert" className="text-destructive">
              {error}
            </p>
          )}
          {saved === spec && (
            <p role="status" className="text-emerald-700">
              Saved.
            </p>
          )}
        </div>

        {onReset && (
          <Button type="button" variant="outline" size="lg" className="w-full" disabled={pending} onClick={() => submit(onReset)}>
            {onCard ? "Reset to the saved query’s chart" : "Reset to Select AI’s pick"}
          </Button>
        )}

        <p className="text-xs leading-5 text-muted-foreground">
          {pick && <>Select AI&rsquo;s pick: {pick.reason.replace(/\.$/, "")}. </>}
          Changes here redraw the chart without running the query again.
        </p>
      </form>
    </section>
  );
}

type Describe = { pending: boolean; error: string | null; onSend: (change: string) => void };

/** The change in words, sent as a follow-up question. The new chart comes as a new answer. */
function DescribeChange({ pending, error, onSend }: Describe) {
  const [text, setText] = useState("");

  return (
    <form
      onSubmit={(event) => {
        event.preventDefault();
        onSend(text.trim());
      }}
    >
      <label htmlFor="describe-change" className="font-medium">
        Describe a change
      </label>
      <div className="mt-1.5 flex gap-2">
        <Input
          id="describe-change"
          value={text}
          maxLength={2000}
          placeholder="Make it a bar chart"
          onChange={(event) => setText(event.target.value)}
          className="h-9"
        />
        <Button type="submit" size="icon-lg" disabled={pending || text.trim() === ""} aria-label={pending ? "Sending" : "Send"}>
          {pending ? <LoaderCircle aria-hidden className="animate-spin motion-reduce:animate-none" /> : <ArrowUp aria-hidden />}
        </Button>
      </div>
      {error && (
        <p role="alert" className="mt-1.5 text-destructive">
          {error}
        </p>
      )}
    </form>
  );
}

type Change = (change: SettingsChange) => void;

/** The number columns, each with its label and line style once it is ticked. A kpi shows just one, so there it's a radio. */
function YColumns({ spec, columns, change }: { spec: ChartSpec; columns: ResultColumn[]; change: Change }) {
  const one = spec.type === "kpi";
  const shown = one ? spec.y.slice(0, 1) : spec.y;
  const chosen = spec.y.map((s) => s.column);
  const numbers = columns.filter((c) => c.type === "number").map((c) => c.name);

  function toggle(column: string, on: boolean) {
    const rest = one ? [] : chosen.filter((name) => name !== column);
    change({ kind: "y", columns: on ? [...rest, column] : rest });
  }

  return (
    <fieldset>
      <legend className="mb-1.5 font-medium">{one ? "Number" : "Y axis"}</legend>
      <ul className="space-y-2.5">
        {/* A chosen column that can't be plotted is listed too, so it can be unticked. */}
        {withChosen(numbers, chosen).map((column) => {
          const series = shown.find((s) => s.column === column);
          return (
            <li key={column}>
              <label className="flex items-center gap-2 font-mono text-xs break-all">
                <input
                  type={one ? "radio" : "checkbox"}
                  name="y-column"
                  checked={series !== undefined}
                  onChange={(event) => toggle(column, event.target.checked)}
                  className="size-4 shrink-0 accent-primary"
                />
                {column}
              </label>
              {series && (
                <div className="mt-1.5 flex gap-2 pl-6">
                  <Input
                    aria-label={`Label for ${column}`}
                    value={series.label}
                    onChange={(event) => change({ kind: "series", column, label: event.target.value })}
                  />
                  {(spec.type === "line" || spec.type === "area") && (
                    <Select
                      items={STYLES}
                      value={series.style}
                      onValueChange={(style) => style && change({ kind: "series", column, style })}
                    >
                      <SelectTrigger aria-label={`Line style for ${column}`} className="w-24 shrink-0">
                        <SelectValue />
                      </SelectTrigger>
                      <Options items={STYLES} />
                    </Select>
                  )}
                </div>
              )}
            </li>
          );
        })}
      </ul>
    </fieldset>
  );
}

function Highlight({ spec, pick, change }: { spec: ChartSpec; pick: ChartSpec | null; change: Change }) {
  const { highlight } = spec;
  const set = (part: Partial<HighlightSpec>) =>
    highlight && change({ kind: "highlight", value: { ...highlight, ...part } });

  function toggle(on: boolean) {
    // Ticking it again brings back Select AI's own highlight, note and all.
    const first = pick?.highlight ?? { rule: "highest y", column: spec.y[0].column, note: "" };
    change({ kind: "highlight", value: on ? first : null });
  }

  return (
    <fieldset className="space-y-2">
      <label className="flex items-center gap-2 font-medium">
        <input
          type="checkbox"
          checked={highlight !== null}
          disabled={highlight === null && spec.y.length === 0}
          onChange={(event) => toggle(event.target.checked)}
          className="size-4 accent-primary"
        />
        Highlight a point
      </label>
      {highlight && (
        <div className="space-y-2 pl-6">
          <Picker label="Point" items={RULES} value={highlight.rule} onPick={(rule) => rule && set({ rule })} />
          <Picker
            label="Of column"
            items={withChosen(
              spec.y.map((s) => s.column),
              [highlight.column],
            ).map((name) => ({ value: name, label: name }))}
            value={highlight.column}
            onPick={(column) => column && set({ column })}
          />
          <label className="flex flex-col gap-1.5 font-medium">
            Note
            <Input value={highlight.note} onChange={(event) => set({ note: event.target.value })} className="h-9" />
          </label>
        </div>
      )}
    </fieldset>
  );
}

type Item<T> = { value: T; label: string };

function Picker<T extends string | null>({
  label,
  items,
  value,
  onPick,
}: {
  label: string;
  items: Item<T>[];
  value: T | null;
  onPick: (value: T | null) => void;
}) {
  return (
    <div>
      <p aria-hidden className="mb-1.5 font-medium">
        {label}
      </p>
      <Select items={items} value={value} onValueChange={onPick}>
        <SelectTrigger aria-label={label} className="w-full data-[size=default]:h-9">
          <SelectValue placeholder="Pick a column" />
        </SelectTrigger>
        <Options items={items} />
      </Select>
    </div>
  );
}

function Options<T extends string | null>({ items }: { items: Item<T>[] }) {
  return (
    <SelectContent alignItemWithTrigger={false}>
      {items.map((item) => (
        <SelectItem key={item.value} value={item.value}>
          {item.label}
        </SelectItem>
      ))}
    </SelectContent>
  );
}

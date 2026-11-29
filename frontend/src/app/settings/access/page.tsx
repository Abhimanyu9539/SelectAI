"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { Alert, AlertDescription } from "@/components/ui/alert";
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
import { Input } from "@/components/ui/input";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { startingRule, withChosen } from "@/lib/access";
import { apiFetch } from "@/lib/api";
import type { AccessRow, Connection, ManagedUser, SchemaTable } from "@/lib/types";
import { useSubmit } from "@/lib/useSubmit";

type Rule = Omit<AccessRow, "id">;

function putRule(rule: Rule) {
  return apiFetch<AccessRow>("/access", { method: "PUT", body: JSON.stringify(rule) });
}

export default function AccessPage() {
  const [picked, setPicked] = useState<string | null>(null);
  // Admin only, so it is also what refuses staff on this page.
  const users = useQuery({ queryKey: ["users"], queryFn: () => apiFetch<ManagedUser[]>("/users") });
  const connections = useQuery({
    queryKey: ["connections"],
    queryFn: () => apiFetch<Connection[]>("/connections"),
  });

  const error = users.error ?? connections.error;
  if (error) {
    return <Problem message={error.message} />;
  }
  if (!users.data || !connections.data) {
    return <p className="text-muted-foreground">Loading…</p>;
  }

  const items = connections.data.map((c) => ({ value: c.id, label: c.status === "disabled" ? `${c.name} (off)` : c.name }));
  const connectionId = picked ?? items[0]?.value;

  return (
    <section>
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h2 className="font-heading text-2xl font-semibold">Access</h2>
          <p className="mt-1 text-muted-foreground">
            What each role can see. A user rule replaces the role&rsquo;s rule for that person.
          </p>
        </div>
        {connectionId && (
          <Select items={items} value={connectionId} onValueChange={setPicked}>
            <SelectTrigger aria-label="Database" className="w-52 bg-card data-[size=default]:h-9">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {items.map((item) => (
                <SelectItem key={item.value} value={item.value}>
                  {item.label}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        )}
      </div>
      {connectionId ? (
        <Rules key={connectionId} connectionId={connectionId} users={users.data} />
      ) : (
        <p className="mt-4 text-muted-foreground">Connect a database first.</p>
      )}
    </section>
  );
}

function Problem({ message }: { message: string }) {
  return (
    <Alert variant="destructive" className="mt-4">
      <AlertDescription>{message}</AlertDescription>
    </Alert>
  );
}

function Rules({ connectionId, users }: { connectionId: string; users: ManagedUser[] }) {
  const [deleting, setDeleting] = useState<AccessRow | null>(null);
  const access = useQuery({
    queryKey: ["access", connectionId],
    queryFn: () => apiFetch<AccessRow[]>(`/access?connection_id=${encodeURIComponent(connectionId)}`),
  });
  const schema = useQuery({
    queryKey: ["schema", connectionId],
    queryFn: () => apiFetch<SchemaTable[]>(`/connections/${encodeURIComponent(connectionId)}/schema`),
  });

  const error = access.error ?? schema.error;
  if (error) {
    return <Problem message={error.message} />;
  }
  if (!access.data || !schema.data) {
    return <p className="mt-4 text-muted-foreground">Loading the rules…</p>;
  }

  const rows = access.data;
  const roleRows = rows.filter((row) => row.role !== null);
  const userRows = rows.filter((row) => row.role === null);
  // A new connection has no staff rule: staff can't use it until an admin saves one here.
  const noStaffRule = !roleRows.some((row) => row.role === "staff");
  const newStaffRule: Rule = {
    connection_id: connectionId,
    role: "staff",
    user_id: null,
    user_email: null,
    ...startingRule(rows, "staff"),
  };
  // One list, so the staff card stays the same card (and shows "Saved") once its rule exists.
  const roleRules: Rule[] = noStaffRule ? [...roleRows, newStaffRule] : roleRows;

  return (
    <div className="mt-4 space-y-4">
      {roleRules.map((rule) => (
        <RuleCard
          key={rule.role}
          rule={rule}
          title={`Role: ${rule.role}`}
          note={rule === newStaffRule ? "Staff have no access to this database until you save this." : undefined}
          schema={schema.data}
        />
      ))}
      {userRows.map((row) => (
        <RuleCard
          key={row.user_id}
          rule={row}
          title={row.user_email ?? "User"}
          schema={schema.data}
          onDelete={() => setDeleting(row)}
        />
      ))}
      <AddUserRule
        connectionId={connectionId}
        rows={rows}
        users={users.filter((user) => !userRows.some((row) => row.user_id === user.id))}
      />
      <Dialog open={deleting !== null} onOpenChange={(open) => !open && setDeleting(null)}>
        <DialogContent>{deleting && <DeleteRule row={deleting} onDone={() => setDeleting(null)} />}</DialogContent>
      </Dialog>
    </div>
  );
}

function RuleCard({
  rule,
  title,
  note,
  schema,
  onDelete,
}: {
  rule: Rule;
  title: string;
  note?: string;
  schema: SchemaTable[];
  onDelete?: () => void;
}) {
  const queryClient = useQueryClient();
  const { pending, error, submit } = useSubmit();
  const [allowed, setAllowed] = useState(rule.allowed_tables);
  const [denied, setDenied] = useState(rule.denied_columns);
  const [ceiling, setCeiling] = useState(String(rule.scan_limit));
  const [saved, setSaved] = useState(false);

  const tables = withChosen(
    schema.map((table) => table.name),
    rule.allowed_tables ?? [],
  );
  const columns = withChosen(
    schema.flatMap((table) => table.columns.map((column) => `${table.name}.${column}`)),
    rule.denied_columns,
  );

  function save(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setSaved(false);
    submit(async () => {
      await putRule({ ...rule, allowed_tables: allowed, denied_columns: denied, scan_limit: Number(ceiling) });
      await queryClient.invalidateQueries({ queryKey: ["access", rule.connection_id] });
      setSaved(true);
    });
  }

  return (
    <form aria-label={title} onSubmit={save} onChange={() => setSaved(false)} className="rounded-2xl border bg-card p-5 shadow-sm">
      <div className="flex items-start justify-between gap-4">
        <div>
          <h3 className="font-semibold">{title}</h3>
          {note && <p className="mt-0.5 text-sm text-amber-700">{note}</p>}
        </div>
        {onDelete && (
          <Button type="button" variant="destructive" onClick={onDelete}>
            Delete rule
          </Button>
        )}
      </div>

      <div className="mt-4 grid gap-6 text-sm lg:grid-cols-[3fr_2fr]">
        <fieldset>
          <legend className="font-medium">Allowed tables</legend>
          <label className="mt-2 flex items-center gap-2">
            <input
              type="checkbox"
              checked={allowed === null}
              // Unticking starts from every table, so nothing is lost until one is unticked.
              onChange={(event) => setAllowed(event.target.checked ? null : tables)}
              className="size-4 accent-primary"
            />
            All tables, including new ones
          </label>
          {allowed !== null && (
            <div className="mt-2 grid gap-x-4 gap-y-1.5 border-t pt-2 sm:grid-cols-2">
              {tables.map((table) => (
                <label key={table} className="flex items-center gap-2 font-mono text-xs">
                  <input
                    type="checkbox"
                    checked={allowed.includes(table)}
                    onChange={(event) =>
                      setAllowed(event.target.checked ? [...allowed, table] : allowed.filter((name) => name !== table))
                    }
                    className="size-4 accent-primary"
                  />
                  {table}
                </label>
              ))}
            </div>
          )}
        </fieldset>

        <div className="space-y-4">
          <div>
            <p aria-hidden className="mb-1.5 font-medium">
              Denied columns
            </p>
            <Select
              multiple
              value={denied}
              onValueChange={(names) => {
                setDenied(names);
                setSaved(false);
              }}
            >
              <SelectTrigger aria-label="Denied columns" className="w-full data-[size=default]:h-9">
                <SelectValue>
                  {(names: string[]) =>
                    names.length === 0 ? "None" : `${names.length} ${names.length === 1 ? "column" : "columns"}`
                  }
                </SelectValue>
              </SelectTrigger>
              <SelectContent alignItemWithTrigger={false}>
                {columns.map((column) => (
                  <SelectItem key={column} value={column} className="font-mono text-xs">
                    {column}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
            {denied.length > 0 && <p className="mt-1.5 font-mono text-xs break-words">{denied.join(", ")}</p>}
          </div>
          <label className="flex flex-col gap-1.5 font-medium">
            Ceiling
            <Input
              type="number"
              required
              min={1_000}
              max={1_000_000_000}
              value={ceiling}
              onChange={(event) => setCeiling(event.target.value)}
              className="h-9"
            />
            <span className="font-normal text-muted-foreground">The highest scan limit they can pick, in rows.</span>
          </label>
        </div>
      </div>

      <div className="mt-4 flex flex-wrap items-center gap-3 text-sm">
        <Button type="submit" size="lg" disabled={pending}>
          Save
        </Button>
        {error && (
          <p role="alert" className="text-destructive">
            {error}
          </p>
        )}
        {saved && (
          <p role="status" className="text-emerald-700">
            Saved. It applies from their next question.
          </p>
        )}
      </div>
    </form>
  );
}

function AddUserRule({ connectionId, rows, users }: { connectionId: string; rows: AccessRow[]; users: ManagedUser[] }) {
  const queryClient = useQueryClient();
  const { pending, error, submit } = useSubmit();
  const [userId, setUserId] = useState<string | null>(null);
  const items = users.map((user) => ({ value: user.id, label: `${user.email} (${user.role})` }));
  const user = users.find((u) => u.id === userId);

  function add() {
    if (!user) {
      return;
    }
    submit(async () => {
      await putRule({
        connection_id: connectionId,
        role: null,
        user_id: user.id,
        user_email: user.email,
        ...startingRule(rows, user.role),
      });
      await queryClient.invalidateQueries({ queryKey: ["access", connectionId] });
      setUserId(null);
    });
  }

  return (
    <div className="rounded-2xl border border-dashed border-input p-5 text-sm">
      <div className="flex flex-wrap items-center gap-3">
        <Select items={items} value={userId} onValueChange={setUserId}>
          <SelectTrigger aria-label="User" className="w-72 bg-card data-[size=default]:h-9">
            <SelectValue placeholder="Pick a user" />
          </SelectTrigger>
          <SelectContent>
            {items.map((item) => (
              <SelectItem key={item.value} value={item.value}>
                {item.label}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
        <Button size="lg" variant="outline" disabled={pending || !user} onClick={add}>
          Add user rule
        </Button>
      </div>
      <p className="mt-2 text-muted-foreground">It starts as a copy of their role&rsquo;s rule.</p>
      {error && (
        <p role="alert" className="mt-2 text-destructive">
          {error}
        </p>
      )}
    </div>
  );
}

function DeleteRule({ row, onDone }: { row: AccessRow; onDone: () => void }) {
  const queryClient = useQueryClient();
  const { pending, error, submit } = useSubmit();

  function remove() {
    submit(async () => {
      await apiFetch(`/access/${row.id}`, { method: "DELETE" });
      await queryClient.invalidateQueries({ queryKey: ["access", row.connection_id] });
      onDone();
    });
  }

  return (
    <>
      <DialogHeader>
        <DialogTitle>Delete this rule?</DialogTitle>
        <DialogDescription>{row.user_email} goes back to their role&rsquo;s rule on this database.</DialogDescription>
      </DialogHeader>
      {error && (
        <p role="alert" className="text-destructive">
          {error}
        </p>
      )}
      <DialogFooter>
        <DialogClose render={<Button variant="outline" />}>Cancel</DialogClose>
        <Button variant="destructive" disabled={pending} onClick={remove}>
          Delete
        </Button>
      </DialogFooter>
    </>
  );
}

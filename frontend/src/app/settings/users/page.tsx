"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus } from "lucide-react";
import { useState } from "react";

import { Avatar } from "@/components/Avatar";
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
import { Switch } from "@/components/ui/switch";
import { apiFetch } from "@/lib/api";
import type { ManagedUser, Role } from "@/lib/types";
import { useSubmit } from "@/lib/useSubmit";

const ROLES: { value: Role; label: string }[] = [
  { value: "staff", label: "Staff" },
  { value: "admin", label: "Admin" },
];

export default function UsersPage() {
  const [adding, setAdding] = useState(false);
  const [resetting, setResetting] = useState<ManagedUser | null>(null);
  const users = useQuery({ queryKey: ["users"], queryFn: () => apiFetch<ManagedUser[]>("/users") });

  if (users.isPending) {
    return <p className="text-muted-foreground">Loading the users…</p>;
  }
  if (users.isError) {
    return (
      <Alert variant="destructive">
        <AlertDescription>{users.error.message}</AlertDescription>
      </Alert>
    );
  }

  return (
    <section>
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h2 className="font-heading text-2xl font-semibold">Users</h2>
          <p className="mt-1 text-muted-foreground">Someone who isn&rsquo;t active can&rsquo;t sign in. Their history is kept.</p>
        </div>
        <Button size="lg" onClick={() => setAdding(true)}>
          <Plus aria-hidden data-icon="inline-start" />
          Add user
        </Button>
      </div>

      <div className="mt-4 overflow-x-auto rounded-2xl border bg-card shadow-sm">
        <table className="w-full text-sm">
          <thead className="bg-muted/60 text-left text-xs text-muted-foreground">
            <tr>
              {["User", "Role", "Active"].map((heading) => (
                <th key={heading} scope="col" className="px-4 py-2.5 font-medium">
                  {heading}
                </th>
              ))}
              <td />
            </tr>
          </thead>
          <tbody>
            {users.data.map((user) => (
              <UserRow key={user.id} user={user} onReset={() => setResetting(user)} />
            ))}
          </tbody>
        </table>
      </div>

      <Dialog open={adding} onOpenChange={setAdding}>
        <DialogContent>
          <AddUserForm onDone={() => setAdding(false)} />
        </DialogContent>
      </Dialog>
      <Dialog open={resetting !== null} onOpenChange={(open) => !open && setResetting(null)}>
        <DialogContent>{resetting && <ResetPasswordForm user={resetting} onDone={() => setResetting(null)} />}</DialogContent>
      </Dialog>
    </section>
  );
}

function UserRow({ user, onReset }: { user: ManagedUser; onReset: () => void }) {
  const queryClient = useQueryClient();
  const { pending, error, submit } = useSubmit();

  function change(body: { role?: Role; is_active?: boolean }) {
    submit(async () => {
      const changed = await apiFetch<ManagedUser>(`/users/${user.id}`, { method: "PATCH", body: JSON.stringify(body) });
      queryClient.setQueryData<ManagedUser[]>(["users"], (users) => users?.map((u) => (u.id === changed.id ? changed : u)));
      // An admin can change their own role, which the top bar and the tabs show.
      await queryClient.invalidateQueries({ queryKey: ["me"] });
    });
  }

  return (
    <tr className="border-t">
      <td className="px-4 py-3">
        <div className="flex items-center gap-3">
          <Avatar name={user.name} />
          <div className="min-w-0">
            <p className="font-medium">{user.name}</p>
            <p className="text-muted-foreground">{user.email}</p>
          </div>
        </div>
        {error && (
          <p role="alert" className="mt-1 text-destructive">
            {error}
          </p>
        )}
      </td>
      <td className="px-4 py-3">
        <RoleSelect
          label={`Role of ${user.email}`}
          value={user.role}
          disabled={pending}
          onChange={(role) => role !== user.role && change({ role })}
        />
      </td>
      <td className="px-4 py-3">
        <Switch
          aria-label={`${user.email} is active`}
          checked={user.is_active}
          disabled={pending}
          onCheckedChange={(is_active) => change({ is_active })}
        />
      </td>
      <td className="px-4 py-3 text-right">
        <Button variant="outline" aria-label={`Reset password of ${user.email}`} onClick={onReset}>
          Reset password
        </Button>
      </td>
    </tr>
  );
}

function RoleSelect({
  label,
  value,
  disabled,
  onChange,
}: {
  label: string;
  value: Role;
  disabled?: boolean;
  onChange: (role: Role) => void;
}) {
  return (
    <Select items={ROLES} value={value} disabled={disabled} onValueChange={(role) => role && onChange(role)}>
      <SelectTrigger aria-label={label} className="w-24">
        <SelectValue />
      </SelectTrigger>
      <SelectContent>
        {ROLES.map((role) => (
          <SelectItem key={role.value} value={role.value}>
            {role.label}
          </SelectItem>
        ))}
      </SelectContent>
    </Select>
  );
}

function AddUserForm({ onDone }: { onDone: () => void }) {
  const queryClient = useQueryClient();
  const { pending, error, submit } = useSubmit();
  const [role, setRole] = useState<Role>("staff");

  function add(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    submit(async () => {
      await apiFetch("/users", {
        method: "POST",
        body: JSON.stringify({ email: form.get("email"), name: form.get("name"), role, password: form.get("password") }),
      });
      await queryClient.invalidateQueries({ queryKey: ["users"] });
      onDone();
    });
  }

  return (
    <form onSubmit={add} className="grid gap-4">
      <DialogHeader>
        <DialogTitle>Add user</DialogTitle>
        <DialogDescription>Pass the password on yourself: Select AI doesn&rsquo;t send emails.</DialogDescription>
      </DialogHeader>
      <label className="flex flex-col gap-1.5 font-medium">
        Email
        <Input name="email" type="email" autoComplete="off" required />
      </label>
      <label className="flex flex-col gap-1.5 font-medium">
        Name
        <Input name="name" autoComplete="off" required />
      </label>
      <div className="flex flex-col gap-1.5 font-medium">
        <span aria-hidden>Role</span>
        <RoleSelect label="Role" value={role} onChange={setRole} />
      </div>
      <PasswordField />
      <FormFooter error={error} pending={pending} action="Add user" />
    </form>
  );
}

function ResetPasswordForm({ user, onDone }: { user: ManagedUser; onDone: () => void }) {
  const { pending, error, submit } = useSubmit();

  function reset(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    submit(async () => {
      await apiFetch(`/users/${user.id}/password`, {
        method: "POST",
        body: JSON.stringify({ password: form.get("password") }),
      });
      onDone();
    });
  }

  return (
    <form onSubmit={reset} className="grid gap-4">
      <DialogHeader>
        <DialogTitle>Reset password</DialogTitle>
        <DialogDescription>
          Set a new password for {user.email} and pass it on yourself. They can change it in My account.
        </DialogDescription>
      </DialogHeader>
      <PasswordField />
      <FormFooter error={error} pending={pending} action="Reset password" />
    </form>
  );
}

/** Shown as typed, because the admin has to pass it on. */
function PasswordField() {
  return (
    <label className="flex flex-col gap-1.5 font-medium">
      Password
      <Input name="password" autoComplete="off" spellCheck={false} required />
      <span className="font-normal text-muted-foreground">At least 10 characters.</span>
    </label>
  );
}

function FormFooter({ error, pending, action }: { error: string | null; pending: boolean; action: string }) {
  return (
    <>
      {error && (
        <p role="alert" className="text-destructive">
          {error}
        </p>
      )}
      <DialogFooter>
        <DialogClose render={<Button variant="outline" />}>Cancel</DialogClose>
        <Button type="submit" disabled={pending}>
          {action}
        </Button>
      </DialogFooter>
    </>
  );
}
